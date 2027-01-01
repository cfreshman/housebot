"""Retained sensor geometry. No capture, model inference, or semantic association."""
import hashlib
import json
from pathlib import Path
import re

import numpy as np

from spatial_ray_search import decision_ray,decision_record,digest,retained_optics,ray_from_calibration
from spatial_query import map_transform


def _view(item,allowed,source):
    src=item['source']
    if src not in allowed or item['sources']!=[src] or (source is not None and source!=src):
        raise ValueError('geometry source unavailable or ambiguous')
    v=item['payload']['view']
    if (v['source']!=src or v['observedAt']!=item['observedAt']
            or not re.fullmatch('[a-f0-9]{64}',v['sha256'])):
        raise ValueError('geometry image binding mismatch')
    size=item['parentSize']
    if type(size) is not list or len(size)!=2 or not all(type(d) is int and d>0 for d in size):
        raise ValueError('invalid geometry parent dimensions')
    w,h=size
    crop=v.get('region') or {}
    bounds=crop.get('pixelBounds') if crop else [0,0,w,h]
    if not isinstance(bounds,list) or len(bounds)!=4 or not all(type(x) is int for x in bounds):
        raise ValueError('missing effective geometry crop bounds')
    l,t,r,b=bounds
    if (not (0<=l<r<=w and 0<=t<b<=h) or [v['width'],v['height']]!=[r-l,b-t]
            or (crop and (crop.get('parentSize')!=size or not v.get('parentSha256')
                          or crop.get('normalized')!=[l/w,t/h,r/w,b/h]))):
        raise ValueError('geometry crop transform mismatch')
    return v,bounds


def _native_box(state,item,view,allowed,dbs,localization):
    from decision_views import selected_view
    from box_pixels import bounds
    eid=item['payload']['decisionEvidenceId']
    record=decision_record(eid,dbs)
    selected=selected_view(record,item['source'])
    if not selected or record['answer'].get('type')!='box':
        raise ValueError('geometry requires original native Box response')
    keys=('source','observedAt','sha256','parentSha256','width','height','region')
    if any(view.get(k)!=selected.get(k) for k in keys):
        raise ValueError('geometry and native Box exposures differ')
    rect=bounds(selected,record['answer']['box'])
    if rect is None or rect[1]!=item['bounds']:
        raise ValueError('geometry differs from native Box bounds')
    return decision_ray(state,eid,item['source'],allowed,dbs,localization=localization)


def _mask(state,item,view,crop):
    from mask_geometry import decode_mask,measure_mask
    # Enforce the original witness/parent alignment and registration history
    # checks BEFORE binding a mask to a ray. No manufactured decision ID.
    B,th,reg,cam=retained_optics(state,item['source'],view)
    payload=item['payload']
    mask=decode_mask(payload['mask'])
    measure=measure_mask(mask,parent_size=item['parentSize'],crop_bounds=crop)
    if measure!=payload['measurement'] or measure['bounds']!=item['bounds']:
        raise ValueError('mask geometry does not reproduce')
    x,y=measure['interiorPoint']
    w,h=item['parentSize']
    # A one-cell region preserves the measured center for all existing ray,
    # rectangle, landmark and pin readers. Do not use a box center or the
    # average of disconnected regions as the location of this image feature.
    cell=[(x-.5)/w,(y-.5)/h,(x+.5)/w,(y+.5)/h]
    link=dict(source=cam['source'],observedAt=cam['observedAt'],parentSha256=cam['frameSha256'],
              parentSize=[w,h],cropBounds=crop,maskSha256=measure['maskSha256'])
    cam.update(geometryId=item.get('geometryId') or item['artifactId'],geometryType='mask2d',
               senseRequestId=item['senseRequestId'],imageSha256=view['sha256'],
               maskSha256=measure['maskSha256'],cropBounds=crop,maskBounds=measure['bounds'],
               interiorPoint=measure['interiorPoint'],primitive='occupied-parent-pixel-center',
               captureStatus='retained sensor mask frame, current visibility unknown')
    ray=ray_from_calibration(cam['source'],cell,B,th,reg,cam)
    # Project the exact pixel center directly as well. This guards against
    # mis-associating the mask with the native dimensions of a different view.
    from spatial_query import rays
    directions,good=rays([(x/w,y/h)],reg,B)
    if not good[0] or not np.allclose(directions[0],ray['centerDirectionXYZ'],rtol=0,atol=1e-12):
        raise ValueError('mask point projection mismatch')
    return dict(item=item,ray=ray,mask=mask,measurement=measure,binding=link,reg=reg,B=B)


def resolve_geometry(state,identity,allowed,dbs,source=None,*,localization=None):
    import sensory_workspace
    from question_evidence import canonical
    if not allowed or not isinstance(identity,str) or not identity:
        raise ValueError('authorized geometry id required')
    item=sensory_workspace.read_item(state,identity,allowed_sources=allowed)
    stable={k:v for k,v in item.items() if k not in ('geometryId','artifactId','evidenceIds','recordedAt')}
    if (item.get('schema')!=1 or identity!=item.get('geometryId') or identity!=item.get('artifactId')
            or hashlib.sha256(canonical(stable).encode()).hexdigest()!=identity
            or (item.get('kind'),item.get('geometryType')) not in (('mask','mask2d'),('box','box2d'))):
        raise ValueError('expected an immutable mask or Box geometry')
    v,crop=_view(item,allowed,source)
    if item['kind']=='box':
        return dict(item=item,ray=_native_box(state,item,v,allowed,dbs,localization))
    if not item.get('evidenceIds'):
        raise ValueError('missing original mask evidence')
    return _mask(state,item,v,crop)


def scan(state,ray,allowed,mesh,*,enrich=True):
    from scan_raycast import intersect_saved_ray
    tr,_,th=map_transform(state)
    if not mesh or mesh.get('mapTransformSha256')!=th or mesh.get('coordinateFrame')!='colmap-world':
        raise ValueError('no scanned mesh configured for current map revision')
    result=intersect_saved_ray(state,mesh,ray,tr,th)
    if enrich:
        from image_geometry import describe_pixels
        from landmark_projection import compare_landmarks,compact_comparison
        result['imageGeometry']=describe_pixels(state,result)
        result['historicalLandmarks']=compact_comparison(compare_landmarks(state,mesh,[ray],allowed))
    return result


def _inside_ranges(state,context):
    from camera_lens import project_display
    from rectangle_bounds import _bearing_box,Unavailable
    ray,reg,mask=context['ray'],context['reg'],context['mask']
    m=context['measurement'];B=context['B']
    room=json.loads((Path(state)/'station-room.json').read_bytes())['room']
    xyz=np.asarray(room['points'],float)
    if room.get('units')!=map_transform(state)[0]['units'] or not np.isfinite(xyz).all():
        raise ValueError('invalid Station landmark binding')
    dims=np.asarray(m['parentSize'])
    l,t,r,b=m['cropBounds']
    C=np.asarray(ray['originXYZ'])
    D=np.asarray(ray['centerDirectionXYZ'])
    uv,valid=project_display(xyz,reg,B)
    def membership(coords):
        xy=np.floor(coords*dims).astype(int)
        ok=(xy[:,0]>=l)&(xy[:,0]<r)&(xy[:,1]>=t)&(xy[:,1]<b)
        ok[ok]=mask[xy[ok,1]-t,xy[ok,0]-l]
        return ok
    inside=valid&membership(uv)
    # A second raw pixel can encode the same bearing. Do not invent a unique
    # branch when the mask's actual support reaches the fold.
    if reg.get('lensModel') is None:
        try:
            _bearing_box({'region':(np.array(m['bounds'])/np.tile(dims,2)).tolist()},reg,False)
        except Unavailable as exc:
            return dict(status='unavailable',reason=str(exc))
    ids=np.flatnonzero(inside)
    if not len(ids):
        return dict(status='unavailable',reason='no-landmark-in-mask')
    ranges=np.linalg.norm(xyz[ids]-C,axis=1)
    order=np.argsort(ranges,kind='stable')
    ranges,ids=ranges[order],ids[order]
    n=len(ids);k=(n-1)//2
    return dict(status='conditional',centerXYZ=(C+ranges[k]*D).tolist(),
                landmarks=dict(count=n,stationPointCount=len(xyz),representativeIndex=int(ids[k]),
                    orderedXYZFloat64LESha256=hashlib.sha256(xyz.astype('<f8',copy=False).tobytes()).hexdigest(),
                    representativeXYZ=xyz[ids[k]].tolist(),representativeUV=uv[ids[k]].tolist()),
                uncertainty=dict(rangeOfCenter=float(ranges[k]),fullRange=ranges[[0,-1]].tolist(),
                                 middleRanges=ranges[[k,n//2]].tolist(),
                                 middleHalfOuter=ranges[[(n-1)//4,n-1-(n-1)//4]].tolist()),
                assumption='Occupied pixel at the lower median slant range of historical map features '
                           'projecting inside this exact mask. Background and occlusion can change this estimate.')


def measure(state,context,receipts,method,basis,allowed,cfg):
    """Catalog path for one mask and an optional explicit peer Box."""
    import object_catalog
    from mask_geometry import mask_floor_contact
    mesh=cfg.get('scanMesh')
    ray=context['ray'];th=ray['mapTransformSha256']
    if th!=basis['mapTransformSha256']:
        raise ValueError('geometry map frame mismatch')
    if len(receipts)!=(1 if method=='matched-centers' else 0):
        raise ValueError('mask catalog needs the original geometry, plus one peer Box only for matched-centers')
    if method=='scan-surface':
        output=scan(state,ray,allowed,mesh)
        return output,None if output['status']=='hit' else 'no-scan-intersection'
    m=context['measurement']
    quality=[dict(parentPixelBounds=m['bounds'],measuredInteriorPoint=m['interiorPoint'],
                  areaPixels=m['area'],maskSha256=m['maskSha256'])]
    rays=[ray]
    if method=='floor-contact':
        estimate=mask_floor_contact(state,ray,m,mask=context['mask'],binding=context['binding'],
                                  full_mask=True,standing_on_floor=True,mesh=mesh)
    elif method=='scan-observer':
        from scan_observer import measured_observer
        estimate=measured_observer(state,ray,cfg,allowed,context=context)
    elif method=='scan-landmarks':
        estimate=_inside_ranges(state,context)
    elif method=='matched-centers':
        eid,record=receipts[0]
        if record['answer']['type']!='box':
            raise ValueError('matching needs one separate peer Box')
        paths=[cfg.get('evidenceDb')]+[b.get('evidenceDb') for b in cfg.get('backends',{}).values()]
        peer={}
        rays.append(decision_ray(state,eid,None,allowed,[p for p in paths if p],localization=peer))
        quality.append(peer)
        estimate=object_catalog._pair(state,rays,basis)
    else:
        raise ValueError('unknown catalog method')
    if map_transform(state)[2]!=th:
        raise ValueError('geometry map frame mismatch')
    if method=='matched-centers':
        reason=None if estimate.get('point') is not None else 'no-common-forward-point'
    else:
        reason=None if estimate.get('status')=='conditional' else estimate.get('reason','unavailable')
    out=dict(schema=1,operation='catalog_mask',coordinateFrame='station-display',units=basis['units'],
             mapTransformSha256=th,method=method,geometryOnly=True,objectIdentityVerified=False,
             rays=rays,localizations=quality,estimate=estimate)
    return out,reason


def geometry(result,ident):
    import object_catalog
    if result['method']!='floor-contact':
        return object_catalog.geometry(result,ident)
    estimate=result['estimate']
    views=[r['camera'] for r in result['rays']]
    return dict(type='conditional-floor-contact',centerXYZ=estimate['centerXYZ'],radius=None,
                views=views,catalogMethod=result['method'],localizations=result['localizations'],
                sourceGeometryReceiptId=ident,objectDepthVerified=False,
                floorContactXYZ=estimate['contactXYZ'],floorPlane=estimate['plane'],
                conditionalBounds=estimate['uncertainty'],uncertainty=estimate['assumption']+
                ' A truncated mask, occlusion or raised support can shift this estimate.',
                geometryReceiptEvidence=dict(id=ident,result=result,observedAt=views[0]['observedAt']))

