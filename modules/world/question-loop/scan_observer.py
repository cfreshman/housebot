"""CPU-only conditional range proposal from observed sparse tracks.

No model or media calls. No activation, label selection, merge, score or pin write.
"""
import json,time
from pathlib import Path
import numpy as np
from scan_observer_index import checksum
from spatial_query import map_transform
from scan_raycast import scan_frame
from spatial_ray_search import decision_record,decision_ray
from rectangle_bounds import _profile,_bearing_box
from landmark_projection import _verified_landmarks,_reference_cameras
from camera_lens import project_display
from world_region import stamp as _iso
from sensory_geometry import resolve_geometry

def stamp(value):
    t=float(value) if type(value)in (int,float) else _iso(value)
    if t is None or not np.isfinite(t):raise ValueError('invalid time')
    return t


def load_index(state,mesh,path,sha256):
    """Build once, then reuse the read-only arrays under a pinned index digest."""
    if checksum(path)!=sha256:raise ValueError('index digest mismatch')
    with np.load(path,allow_pickle=False) as file:
        data={key:file[key] for key in file.files}
    meta=json.loads(str(data.pop('meta')))
    _,_,th=map_transform(state);_,frame=scan_frame(state,mesh,th)
    _,structure=_verified_landmarks(state,mesh,th)
    _,poses=_reference_cameras(state,mesh,th,structure)
    if (meta['schema']!=1 or meta['map']!=th or meta['meshToStation']!=frame or meta['mesh']!=mesh['sha256']
            or meta['structure']!=structure or meta['verifiedPoses']!=poses or checksum(path)!=sha256):
        raise ValueError('inconsistent observation index')
    for a in data.values():a.flags.writeable=False
    return dict(**data,meta=meta,sha256=sha256)


def _support(index,kept,C,D):
    """Projecting near a camera is not proof of observation; require reciprocal tracks."""
    row=index['row'];observer=index['observer'];centers=index['centers']
    contributing=kept[row]
    cameras=observer[contributing];point_ids=row[contributing]
    voters=np.unique(cameras)
    if not len(voters):return []
    order=np.lexsort((index['cameras'][voters],np.linalg.norm(centers[voters]-C,axis=1)))
    # Camera agreement can be an exact repetition of the same map track.
    # Keep that measurement, then remove every track from the first camera
    # before asking the nearest remaining observer for a separate estimate.
    ordered=voters[order]
    first=point_ids[cameras==ordered[0]]
    distinct=~np.isin(point_ids,first)
    batches=[(i,point_ids[cameras==i]) for i in ordered[:2]]
    if distinct.any():
        remaining=np.bincount(cameras[distinct],minlength=len(centers))
        alt=ordered[remaining[ordered]>0][0]
        batches.append((alt,point_ids[distinct&(cameras==alt)]))
    proposals=[]
    for i,refs in batches:
        ranges=np.linalg.norm(index['xyz'][refs]-C,axis=1)
        # Select actual order statistics, never an average of separate layers.
        rank=np.argsort(ranges,kind='stable');n=len(refs);k=(n-1)//2
        ref=refs[rank[k]];t=float(ranges[rank[k]])
        sample=ranges[rank];P=C+D*t;delta=P-centers[i]
        if np.linalg.norm(delta)==0:angle=None
        else:angle=float(np.degrees(np.arctan2(np.linalg.norm(np.cross(D,delta)),D@delta)))
        proposals.append(dict(scanImageId=int(index['cameras'][i]),eyeDistance=float(np.linalg.norm(centers[i]-C)),
            viewingAngleDegrees=angle,uniqueTracks=n,representativePointId=int(index['ids'][ref]),
            range=t,fullRange=sample[[0,-1]].tolist(),middleHalfOuter=sample[[(n-1)//4,n-1-(n-1)//4]].tolist(),
            centralPair=sample[[k,n//2]].tolist(),medianAbsoluteDeviation=float(np.median(np.abs(sample-t)))))
    if len(proposals)>1:
        second=proposals[1]
        second['sharedWithFirst']=int(np.count_nonzero((cameras==ordered[1])&~distinct))
        second['additionalTracks']=second['uniqueTracks']-second['sharedWithFirst']
        second['sameRepresentativeTrack']=second['representativePointId']==proposals[0]['representativePointId']
    return proposals


def proposal(state,mesh,index,*,allowed_sources,decision_dbs,ray=None,mask_context=None,
             subset='registration',min_support=1,asof=None,known_at=None,cost=None):
    """Exactly one retained Box ray or resolved mask context. Caller chooses support policy.

    Defaults to the same map features used by registration. min_support is applied
    after choosing the nearest observer, with no substitution. All units unscaled.
    """
    start=time.perf_counter()
    try:
        return _proposal(Path(state),mesh,index,set(allowed_sources),decision_dbs,ray,mask_context,
                         subset,min_support,asof,known_at)
    except (OSError,TypeError,AttributeError,KeyError,ValueError,IndexError,ArithmeticError) as exc:
        return dict(status='unavailable',reason='unverified-source-optics-index-or-domain',
                    detail=str(exc) if isinstance(exc,ValueError) else type(exc).__name__)
    finally:
        if cost is not None:cost.update(elapsedMs=(time.perf_counter()-start)*1000)


def _proposal(state,mesh,index,allowed,dbs,ray,mask,subset,minimum,asof,known):
    if (mask is None)==(ray is None) or not allowed:raise ValueError('one authorized geometry required')
    if type(minimum)is not int or minimum<1 or subset not in ('registration','all'):
        raise ValueError('invalid observation option')
    tr,B,th=map_transform(state)
    meta=index['meta']
    if meta['map']!=th or meta['mesh']!=mesh['sha256'] or meta['meshToStation']!=scan_frame(state,mesh,th)[1]:
        raise ValueError('index map revision mismatch')
    if mask is not None:
        gid=mask['item']['geometryId']
        actual=resolve_geometry(state,gid,allowed,dbs)
        if actual['item']['kind']!='mask' or actual['ray']!=mask['ray']:raise ValueError('mask ray mismatch')
        ray=actual['ray'];mask=actual
        when=actual['item']['recordedAt'];source=dict(geometryId=gid,maskSha256=actual['measurement']['maskSha256'])
    else:
        camera=ray['camera']
        identity=camera['decisionEvidenceId']
        rec=decision_record(identity,dbs)
        if rec['answer']['type']!='box' or ray!=decision_ray(state,identity,camera['source'],allowed,dbs):
            raise ValueError('expected original Box')
        when=rec['receivedAt'];source=dict(decisionEvidenceId=identity)
    camera=ray['camera']
    if ((asof is not None and stamp(camera['observedAt'])>stamp(asof)) or
            (known is not None and stamp(when)>stamp(known))):
        raise ValueError('source outside requested time bounds')
    reg=_profile(state,ray,th,B)
    source.update(source=ray['source'],frameSha256=camera['frameSha256'],observedAt=camera['observedAt'],
                  registrationSha256=camera['registrationSha256'],lensEpoch=camera['lensEpoch'],
                  rayEvidenceSha256=ray['rayEvidenceSha256'])
    if mask is not None:
        m=mask['measurement'];dims=np.asarray(m['parentSize'])
        region=np.array(m['bounds'])/np.tile(dims,2)
    else:region=ray['region']
    _bearing_box(dict(region=region),reg,False)
    if subset=='registration' and not meta['hasRegistrationSubset']:raise ValueError('registration subset unavailable')
    idx=np.flatnonzero(index['registered']) if subset=='registration' else np.arange(len(index['xyz']))
    uv,ok=project_display(index['xyz'][idx],reg,B)
    if mask is not None:
        x,y=np.floor(uv*dims).astype(int).T
        l,t,r,b=m['cropBounds']
        ok &= (x>=l)&(x<r)&(y>=t)&(y<b)
        ok[ok]=mask['mask'][y[ok]-t,x[ok]-l]
    else:
        lo,hi=np.asarray(region).reshape(2,2)
        ok &= ((uv>=lo)&(uv<=hi)).all(1)
    kept=np.zeros(len(index['xyz']),bool);kept[idx[ok]]=True
    C=np.asarray(ray['originXYZ']);D=np.asarray(ray['centerDirectionXYZ'])
    choices=_support(index,kept,C,D)
    out=dict(status='unavailable',method='nearest-observing-camera-v2',source=source,
             coordinateFrame='station-display',units=tr['units'],mapTransformSha256=th,
             indexSha256=index['sha256'],subset=subset,projectedCount=int(ok.sum()),minimumSupport=minimum,
             assumption='The selected point is at the lower median range of projected map features observed '
                        'by the closest supporting scan camera. These could be background or belong to other objects.')
    if map_transform(state)[2]!=th:raise ValueError('map changed')
    if not choices:return dict(**out,reason='no-observed-track')
    out.update(selected=choices[0])
    if len(choices)>1:
        out.update(secondObserver=choices[1],observerChange=float(abs(choices[1]['range']-choices[0]['range'])))
    if len(choices)>2:
        out['separateTracks']=choices[2]
        out['trackSensitivity']=abs(choices[2]['range']-choices[0]['range'])
    if choices[0]['uniqueTracks']<minimum:return dict(**out,reason='insufficient-tracks-for-caller-policy')
    out.update(status='conditional',centerXYZ=(C+D*choices[0]['range']).tolist(),
               objectDepthVerified=False,identityVerified=False,visibilityVerified=False)
    return out



# Catalog adapter. Resolves a hash-bound, camera-independent support index by mesh.
def observation_index(state,mesh):
    import re
    mesh_id=mesh['sha256']
    if not re.fullmatch('[a-f0-9]{64}',mesh_id):raise ValueError('invalid scan ID')
    binding=json.loads((Path(__file__).with_name('scan-observers')/(mesh_id+'.json')).read_bytes())
    sha=binding['sha256']
    if binding['schema']!=1 or binding['mesh']!=mesh_id or not re.fullmatch('[a-f0-9]{64}',sha):
        raise ValueError('unbound observer index')
    path=Path(state)/'calibration'/'scan-observers'/(sha+'.npz')
    result=load_index(state,mesh,path,sha)
    if any(binding.get(key)!=value for key,value in result['meta'].items()):
        raise ValueError('observer index manifest mismatch')
    return result


def _comparison(ray,estimate,floor):
    """Scale the same center and lower-edge observation to an alternative range.

    Signed height uses the measured floor normal and offset in map coordinates.
    Disagreement can also mean truncation, overhang, occlusion or raised support.
    """
    if not floor or floor.get('status')!='conditional':return None
    C=np.asarray(ray['originXYZ'])
    n=np.asarray(floor['plane']['normal']);offset=floor['plane']['offset']
    contact=np.asarray(floor['contactXYZ'])
    base=float(np.linalg.norm(np.array(floor['centerXYZ'])-C))
    if not base>0:return None
    def height(t):return float((C+(contact-C)*(t/base))@n+offset)
    selected=estimate['selected']
    return dict(uprightFloorRange=base,lowerEdgeHeight=height(selected['range']),
                middleHalfHeights=sorted(height(t) for t in selected['middleHalfOuter']),
                interpretation='Signed departure from the floor plane if the same bottom edge and center are placed at this range. A negative height is below that plane. Conditional on a full upright object, visible base and level floor.')


def measured_observer(state,ray,cfg,allowed,*,context=None,floor=None,index=None):
    """Conditional alternative for one verified mask or Box, no automatic pin writes."""
    try:
        mesh=cfg['scanMesh']
        dbs=[cfg.get('evidenceDb')]+[b.get('evidenceDb') for b in cfg.get('backends',{}).values()]
        if index is None:index=observation_index(state,mesh)
        out=proposal(state,mesh,index,allowed_sources=allowed,decision_dbs=[b for b in dbs if b],
                     ray=ray if context is None else None,mask_context=context,subset='all')
        if out['status']!='conditional':return out
        if floor is None:
            if context is None:
                from floor_contact import floor_contact
                floor=floor_contact(state,ray,mesh=mesh,full_box=True,standing_on_floor=True)
            else:
                from mask_geometry import mask_floor_contact
                floor=mask_floor_contact(state,ray,context['measurement'],mask=context['mask'],binding=context['binding'],
                                         full_mask=True,standing_on_floor=True,mesh=mesh)
        comparison=_comparison(ray,out,floor)
        if comparison:out['floorComparison']=comparison
        if map_transform(state)[2]!=out['mapTransformSha256']:raise ValueError('map changed')
        return out
    except (OSError,ArithmeticError,TypeError,KeyError,IndexError,AttributeError,ValueError):
        return dict(status='unavailable',reason='no-verified-observer-depth-for-this-source-and-scan')
