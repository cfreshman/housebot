"""Compare retained audio marker times to actual video packet arrivals, without moving either clock."""
from pathlib import Path
from collections import Counter
from bisect import bisect_left
import time
import history_sensor as h,sensory_workspace as sw,sample_lineage as sl
import camera_replay as cr,native_steps as ns,sensor_archive as archive
import local_clip_broker as ring

BASIS=('Video packet starts near an original detected sound sample. Times compare archive receipt '
       'with nominal microphone sample time. No shared physical clock, speaker, identity, '
       'optical exposure or common cause is established. The original observations are unchanged.')

def select_marker(state,query,allowed,known):
    key={k:query[k]for k in ('artifactId','senseRequestId')if query.get(k)}
    if not key:return
    _,rows=sw._selected(state,key,allowed)
    marks=[a for a in rows if a['kind']=='sound-change']
    if len(marks)!=1:return
    event=marks[0]
    sw._scope(event['sources'],allowed)
    if h.seconds(event['recordedAt'])>known:return
    data=event['payload']['change']
    parents=[sw.read_item(state,k,allowed_sources=allowed,known_at=known)for k in event['derivedFrom']]
    clips=[a for a in parents if a['kind']=='audio'and a['source']==event['source']]
    if len(clips)!=1:return
    clip=clips[0];coverage=clip['payload']['coverage']
    saved=sl.recorded(coverage);sample=data['sampleIndex']
    if not saved or not(type(sample)is int and 0<=sample<saved.count)or saved.source!=clip['source']:return
    at=saved.boundary_ns(sample)
    if abs(sl.us(data['observedAt'])*1000-at)>500 or at>known*1.e9:return
    return dict(source=event['source'],markerArtifactId=event['artifactId'],audioArtifactId=clip['artifactId'],
          observedAt=data['observedAt'],sampleIndex=sample,sampleRate=coverage['sampleRate'],sampleUtcNs=str(at),
          interval=clip['interval'],detectorWindowMs=data.get('analysisWindowMs'),kind=data.get('kind'))

def groups(state,src,marker,known):
    """Choose neighbors only within a single local archive epoch and the measured audio interval."""
    d=cr.directory(state,src);t=int(marker['sampleUtcNs'])
    start=max(h.seconds(marker['interval']['startAt']),time.time()-archive.WEEK)
    end=min(h.seconds(marker['interval']['endAt']),known)
    if not d or not start<=t/1e9<end:return
    for epoch,data,index in cr._streams(d,src,max(time.time()-archive.WEEK,start-3),min(known,end+1),locations=True):
        records=[];seen=Counter()
        for tick,pos in ns.native_packet_times(data,0,1<<33):
            v=ns._clock(data,index,pos,tick)
            if not v:continue
            k=int(v['packetUtcNs'])
            if start<=k/1.e9<end:
                records.append(dict(**v,sourcePts90k=tick,deltaMs=round((k-t)/1.e6,6)))
                seen[tick]+=1
        if len(records)<2:continue
        records.sort(key=lambda r:int(r['packetMonotonicNs']))
        matches=[]
        for a,b in zip(records,records[1:]):
            if not(int(a['packetUtcNs'])<=t<int(b['packetUtcNs'])):continue
            if (a['sourcePts90k']>=b['sourcePts90k']or seen[a['sourcePts90k']]!=1 or seen[b['sourcePts90k']]!=1):continue
            if int(a['packetMonotonicNs'])>=int(b['packetMonotonicNs']):continue
            matches.append((a,b))
        if len(matches)==1:
            yield epoch,matches[0],data


def _render(src,epoch,pair,data):
    import av,io
    with av.open(io.BytesIO(data),mode='r',format='mpegts')as c:
        if len(c.streams.video)!=1:return
        dec=c.streams.video[0].codec_context
        size=[dec.width,dec.height]
    if not all(type(x)is int and x>0 for x in size):return
    pts=[r['sourcePts90k']for r in pair]
    frames=dict(cr._decode(data,pts,*size))
    if set(frames)!=set(pts):return
    answer=[]
    for r in pair:
        raw=frames[r['sourcePts90k']]
        obs={**r,'jpegSha256':ring.digest(raw)}
        v,_=ns._view(src,obs,epoch,[0,0,*size],size,raw,full=True)
        answer.append((v,obs))
    return answer

def inspect(state,db,store,cams,mic,args,allowed,known):
    import media_reference as mm
    if not mic or not cams or not (args.get('artifactId')or args.get('senseRequestId')):return
    marker=select_marker(state,args,allowed,known)
    if not marker or marker['source']!=mic:return
    sw._scope([*cams,mic],allowed)
    # The historical sample clock belongs to the exact original recording.
    with sw.connection(state)as c:
        audio=sw._artifact(c,marker['audioArtifactId'],allowed,known_at=known)
        bound=mm._plan(c,state,[audio],allowed,None,known)
    frame,_,wav=bound.materialize()
    if ring.digest(wav)!=audio['sampleSha256']:return
    result=dict(marker=marker,basis=BASIS,views=[])
    for src in cams:
        try:
            options=list(groups(state,src,marker,known))
            if len(options)!=1:
                result['views'].append(dict(source=src,status='unavailable',reason='No unique camera packet pair around the marker.'))
                continue
            epoch,pair,data=options[0]
            images=_render(src,epoch,pair,data)
            if not images or cr.directory(state,src)is None or any(int(r['packetUtcNs'])/1e9<time.time()-archive.WEEK for r in pair):
                result['views'].append(dict(source=src,status='unavailable',reason='The selected packet images could not be decoded.'))
                continue
            bound.check()
            rid=sw._sha(['sound-marker-pictures-v1',marker,src,images])
            frame_times=[v['observedAt']for v,_ in images]
            span=dict(startAt=min(frame_times),endAt=max(frame_times))
            req=sw.envelope('marker-pictures',rid,[src,mic],span['endAt'],interval=span)
            entries=[]
            with sw.connection(store,True)as c:
                for i,(v,m)in enumerate(images):
                    image=sw.image_artifact(c,req,v,i)
                    entries.append(dict(deltaMs=m['deltaMs'],packetUtcNs=m['packetUtcNs'],sourcePts90k=m['sourcePts90k'],
                              original=dict(artifactId=image['artifactId'],format='original')))
                summary=dict(source=src,frames=entries,marker=marker,
                    sourceIntervalMs=round((pair[1]['sourcePts90k']-pair[0]['sourcePts90k'])/90,6),
                    packetIntervalMs=round(pair[1]['deltaMs']-pair[0]['deltaMs'],6))
                parents=[marker['markerArtifactId'],marker['audioArtifactId'],*[i['original']['artifactId']for i in entries]]
                obj=sw.add(c,req,'marker-pictures','comparison',dict(measurement=summary),sources=[src,mic],
                    parents=parents,interval=span,markerPictures=summary,basis=BASIS)
                req['observations']=[sw.compact(obj)];req['evidenceIds']=obj['evidenceIds']
                sw.finish(c,req,BASIS)
            if db:sw._new_evidence(db,store,[obj],allowed)
            result['views'].append(dict(**summary,status='measured',artifactId=obj['artifactId'],senseRequestId=rid,evidenceIds=obj['evidenceIds']))
        except (ValueError,TypeError,KeyError,OSError,IndexError,ImportError,cr.subprocess.SubprocessError):
            result['views'].append(dict(source=src,status='unavailable',reason='Original camera evidence unavailable.'))
    return result
