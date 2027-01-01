"""Recover exactly selected camera pixels from the independently managed sampled archive."""
import io,time,math
from pathlib import Path
import sensory_workspace as sw
from sample_lineage import us
from sensor_archive import policy,archived,retention

def _identity(v,m):
    if not (v.get('source')==m.get('source') and v.get('observedAt')==m.get('observedAt')
            and m.get('mediaType')=='video-frame'):
        return False
    incoming=v.get('captureClock')or v.get('clock')or{}
    recorded=m.get('captureClock')or{}
    if 'streamEpoch' in recorded and 'transportEpoch' not in recorded:
        # Enrolled camera packets have no MPEG-TS decoder. Require the actual
        # archived packet, the full captured clock and the exact selected bytes.
        # Independent registration metadata is attached after packet archival.
        # This recovery verifies pixels only. Reopening a ray separately requires
        # its exact map, calibration and same-frame optical witness.
        if m.get('lensEpoch')is not None and v.get('lensEpoch')!=m.get('lensEpoch'):return False
        packet=m.get('packetIdentity')
        return (isinstance(packet,str) and bool(packet) and v.get('packetIdentity')==packet
                and bool(recorded['streamEpoch']) and type(recorded.get('sequence')) is int
                and type(recorded.get('receivedUtcNs')) is int and incoming==recorded)
    if v.get('lensEpoch')!=m.get('lensEpoch'):return False
    return all(incoming.get(k) is not None and incoming.get(k)==recorded.get(k)
               for k in ('transportEpoch','decoderEpoch','sourcePts','sourceTimebaseNumerator','sourceTimebaseDenominator'))

def _pixels(c,item,v,meta,raw,allowed,visited):
    """Re-run only an original deterministic crop, never a semantic overlay or a current camera operation."""
    if not _identity(v,meta)or v.get('annotated') or v.get('legacyArchiveInput'):return None
    derivative=v.get('derivation')or{}
    kind=derivative.get('format')
    if kind not in (None,'crop'):return None
    geometry=sw.sensor_view(v)
    if geometry['parentSize']!=[meta['width'],meta['height']]:return None
    left,top,right,bottom=geometry['bounds']
    if not (0<=left<right<=meta['width'] and 0<=top<bottom<=meta['height'] and
            v['width']==right-left and v['height']==bottom-top):return None
    if v['sha256']==meta['sha256'] and not v.get('region'):return raw
    if v.get('parentSha256')!=meta['sha256']:return None
    region=v.get('region')or{}
    if kind is None and region.get('requested'):
        from ask_decision_adapter import image_region
        made,pixels=image_region(meta,raw,region['requested'])
        if made['region']['pixelBounds']!=geometry['bounds']:return None
    elif kind=='crop':
        from PIL import Image
        prior=derivative.get('fromImageSha256')
        holder=raw;u=0;y=0
        if prior!=meta['sha256']:
            holder=None
            ancestors=[*item.get('derivedFrom',[]),*derivative.get('artifactIds',[]),
                       *(v.get('referenceBinding')or{}).get('artifactIds',[])]
            for key in dict.fromkeys(ancestors):
                if not key or key in visited:continue
                try:
                    parent=sw._artifact(c,key,allowed)
                except (KeyError,TypeError,ValueError):continue
                pv=parent['payload'].get('view')or{}
                if not pv or pv.get('sha256')!=prior or parent['payload'].get('legacyProjection'):continue
                data=_pixels(c,parent,pv,meta,raw,allowed,visited|{key})
                if data is not None and sw.digest(data)==prior:
                    u,y=sw.sensor_view(pv)['bounds'][:2]
                    if u<=left<right<=u+pv['width'] and y<=top<bottom<=y+pv['height']:
                        holder=data;break
            if holder is None:return None
        with Image.open(io.BytesIO(holder))as im:
            patch=im.convert('RGB').crop((left-u,top-y,right-u,bottom-y))
            _,pixels=sw._derived(meta,patch,'crop',geometry['bounds'],[])
    else:return None
    if sw.digest(pixels)!=v['sha256']:return None
    return pixels

def recover(state,c,item,allowed):
    """No new exposure or lifetime. Require the exact old parent and selected-byte hash."""
    if state is None or policy(state)is None:return None
    payload=item.get('payload') or {};view=payload.get('view')or{}
    if not view or payload.get('legacyProjection')or view.get('legacyArchiveInput'):return None
    src=view.get('source')
    if not src or src not in item['sources']:return None
    sw._scope(item['sources'],allowed);sw._scope([src],allowed)
    try:
        at=us(view['observedAt'])/1e6
        if not 0<=time.time()-at<retention(state,0):return None
        if item.get('kind')=='time-union':
            from time_union import recover as replay_union
            return replay_union(state,c,item,allowed)
        import native_reopen,camera_replay
        if native_reopen.native(view):
            original=native_reopen.recover(state,[view],allowed).get(camera_replay.identity(view))
            if not original:return None
            m,b=original
            result=_pixels(c,item,view,m,b,allowed,{item['artifactId']})
            if result is None or sw.digest(result)!=view['sha256']:return None
            return result
        if view.get('transportFrame'):
            from native_steps import replay
            return replay(state,view,allowed)
        parent=view.get('parentSha256')or view['sha256']
        records=[(m,b)for t,m,b in archived(state,src,at-.000001,at+.000001,'video-frame')
                 if _identity(view,m) and m.get('sha256')==parent and sw.digest(b)==parent]
        if not records:
            import camera_replay
            found=camera_replay.recover(state,[view],allowed).get(camera_replay.identity(view))
            if found and _identity(view,found[0]):records=[found]
        if len(records)!=1:return None
        m,b=records[0]
        result=_pixels(c,item,view,m,b,allowed,{item['artifactId']})
        if (result is None or not 0<=time.time()-at<retention(state,0)or
                sw.digest(result)!=view['sha256']):return None
        return result
    except (AttributeError,TypeError,ValueError,ArithmeticError,KeyError,IndexError,OSError):
        return None
