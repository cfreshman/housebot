"""Shared calibrated sphere-to-camera crop planner. No detector, capture, network, or raw output.

Coordinates are station display XYZ (unscaled reconstruction units unless map says otherwise).
A crop is a calibrated *possible line of sight*, not proof of visual visibility or occlusion.
Current authority is separate from cached registration. Never treat a last-known crop as current geometry.
"""
import datetime as dt, hashlib, json, math, re, sys, time
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
WORLD=HERE.parent.parent/'src/housebot/world'
sys.path.insert(0,str(WORLD))
from camera_lens import camera_points_to_uv,pixel_to_tangent,project_display,alternate,valid_model,DIM
from camera_validity import current_validity

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def optional(path):
    try:return read(path)
    except (OSError,ValueError):return {}
def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def stamp(value):
    try:return dt.datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()
    except (ValueError,AttributeError,TypeError):return None

def camera_domain(cam):
    if alternate(cam):
        m=cam['lensModel']
        if not valid_model(m):raise ValueError('unvalidated alternate lens')
        b=np.asarray(m['validAltBounds'],float)
        hull=np.asarray(m.get('validAltHull',[]),float)
        if hull.ndim==2 and hull.shape[1]==2 and len(hull)>=3:return b,hull
        return b,np.array([[b[0],b[1]],[b[2],b[1]],[b[2],b[3]],[b[0],b[3]]])
    return np.array([0.,0.,1.,1.]),np.array([[0.,0.],[1.,0.],[1.,1.],[0.,1.]])

def unit_rays(uv,cam):
    xy,ok=pixel_to_tangent(uv,cam)
    q=np.column_stack([xy,np.ones(len(xy))])
    q/=np.linalg.norm(q,axis=1)[:,None]
    return q,ok

def edge_samples(hull,step=.001):
    parts=[]
    for a,b in zip(hull,np.roll(hull,-1,axis=0)):
        n=max(2,int(np.ceil(np.linalg.norm(b-a)/step))+1)
        t=np.linspace(0,1,n)
        parts.append(a[None,:]*(1-t[:,None])+b[None,:]*t[:,None])
    return np.concatenate(parts)

def cone_rays(q,radius,samples=1024):
    d=float(np.linalg.norm(q));n=q/d
    alpha=math.asin(min(1.,radius/d));ea=np.zeros(3);ea[np.argmin(np.abs(n))]=1
    e1=np.cross(n,ea);e1/=np.linalg.norm(e1);e2=np.cross(n,e1)
    angles=np.linspace(0,2*math.pi,samples,endpoint=False)
    boundary=n*math.cos(alpha)+(np.cos(angles)[:,None]*e1+np.sin(angles)[:,None]*e2)*math.sin(alpha)
    return n,alpha,np.vstack((n,boundary))

def broad_outer(q,cam):
    """The legacy SuperView deformation can be nonmonotonic near the side.
    Preserve a second inverse-consistent pixel branch only as a conservative possible
    ray footprint; do not invent a new lens or use it for triangulation.
    """
    s=float(cam.get('stretch',0))
    if alternate(cam) or not 1/3<s<1:return np.empty((0,2))
    q=np.asarray(q,float);front=q[:,2]>1e-8
    t=q[:,:2]/np.maximum(q[:,2,None],1e-8);r=np.linalg.norm(t,axis=1)
    th=np.arctan(r);pix=t*((th+cam['k']*th**3)/np.maximum(r,1e-9))[:,None]*cam['f']
    half_width=DIM[0]/2
    target=np.abs(pix[:,0]/half_width);peak=math.sqrt(1/(3*s))
    ok=front&(target>=1-s-1e-9)&(target<=peak*(1-s*peak*peak)+1e-9)
    low=np.full(len(q),peak);hi=np.ones(len(q))
    for _ in range(28):
        mid=(low+hi)*.5;gt=mid*(1-s*mid*mid)>target
        low=np.where(gt,mid,low);hi=np.where(gt,hi,mid)
    raw=np.sign(pix[:,0])*(low+hi)*.5*half_width
    uv=np.column_stack([raw+cam['cx'],pix[:,1]+cam['cy']])/DIM
    ok&=np.isfinite(uv).all(1)&((uv>=0)&(uv<=1)).all(1)
    uv=uv[ok]
    if not len(uv):return uv
    found,valid=unit_rays(uv,cam);expected=q[ok]/np.linalg.norm(q[ok],axis=1)[:,None]
    valid&=(np.sum(found*expected,axis=1)>1-1e-8)
    return uv[valid]

def calibration_padding(p90,cam=None):
    """Legacy optics were fitted on DIM, including when ingesting downsampled frames.

    The PnP statistic is a focal-scaled undistorted residual. Existing image
    margins are a search heuristic, not calibrated raw-pixel uncertainty.
    """
    value=10. if p90 is None else float(p90)
    if not math.isfinite(value) or value<0:raise ValueError('invalid calibration error')
    model=(cam or {}).get('opticalModel')or{}
    if model.get('kind')=='pinhole-radial-v1':
        # Initializer validates in width-1280 pixels, preserving aspect.
        return (2.*value+4.)/np.array([1280.,1280.*model['height']/model['width']])
    return (2.*value+4.)/DIM


def ambiguous_center(q,cam,primary):
    """Return both inverse-consistent projections when the broad horizontal cubic folds."""
    outer=broad_outer(np.asarray(q,float).reshape(1,3),cam)
    if not len(outer):return {}
    # Distinct above the two numerical inverse solvers' precision.
    if np.max(np.abs(outer[0]-primary))<=1e-7:return {}
    return {'centerProjection':{
        'status':'multiple-modeled-pixels',
        'space':'normalized parent frame',
        'candidates':[np.asarray(primary).tolist(),outer[0].tolist()],
        'note':'The legacy centerNormalized value is the inner solution. Both pixels satisfy the lens model. Neither establishes visibility.'}}


def sphere_crop(point,radius,cam,basis,*,require_center=False):
    b,hull=camera_domain(cam)
    q=(np.asarray(point,float)-np.asarray(cam['position_display'],float))@np.asarray(basis,float).T@np.asarray(cam['R_world_to_camera'],float).T
    d=float(np.linalg.norm(q))
    center_uv,center_ok=camera_points_to_uv(q.reshape(1,3),cam)
    center_valid=bool(center_ok[0])
    if require_center and not center_valid:
        return {'region':None,'intersection':'center-outside-calibrated-image','centerInCalibratedImage':False,'visibility':'target center is not in calibrated camera image'}
    projection=ambiguous_center(q,cam,center_uv[0]) if center_valid else {}
    pad=calibration_padding(cam.get('p90_reprojection_px'),cam)
    pad_native=float(pad[0]*DIM[0])
    if d<=radius:
        return {**projection,'region':b.tolist(),'intersection':'camera-inside-sphere','calibratedSupport':b.tolist(),'padNativePx':pad_native,'partialCalibration':alternate(cam),'visibility':'occlusion unknown','centerInCalibratedImage':center_valid,'centerNormalized':center_uv[0].tolist() if center_valid else None}
    if q[2]+radius<=.06:
        return {'region':None,'intersection':'behind-calibrated-camera','visibility':'not in forward hemisphere'}
    n,alpha,cone=cone_rays(q,radius)
    cutoff=math.cos(alpha)
    # Cone surface (center + tangent rays) captures silhouette extrema, including small
    # spheres between grid samples. Separately intersect all calibrated image/support edges.
    uv,valid=camera_points_to_uv(cone,cam)
    parts=[uv[valid],broad_outer(cone,cam)]
    boundary=edge_samples(hull)
    grid=np.stack(np.meshgrid(np.linspace(b[0],b[2],129),np.linspace(b[1],b[3],73)),axis=-1).reshape(-1,2)
    domain=np.vstack((boundary,grid));rays,good=unit_rays(domain,cam);dots=rays@n
    hits=good&(dots>=cutoff-1e-10)
    parts.append(domain[hits])
    pts=np.vstack([x for x in parts if len(x)]) if any(len(x) for x in parts) else np.empty((0,2))
    nearest=float(np.max(dots[good])) if np.any(good) else -1.
    # When a cone only grazes an edge, refine the best sampled neighborhoods instead
    # of reporting a false absence. A no-hit result remains qualified ('no sampled
    # intersection') unless the sphere lies completely behind the camera.
    if not len(pts) and nearest>math.cos(min(math.pi,alpha+.03)):
        top=np.argsort(np.where(good,dots,-np.inf))[-8:]
        delta=np.stack(np.meshgrid(np.linspace(-.012,.012,31),np.linspace(-.012,.012,31)),axis=-1).reshape(-1,2)
        local=np.unique(np.clip((domain[top,None,:]+delta[None,:,:]).reshape(-1,2),b[:2],b[2:]),axis=0)
        rr,gg=unit_rays(local,cam);dd=rr@n;ok=gg&(dd>=cutoff-1e-10)
        if np.any(ok):pts=local[ok]
        if np.any(gg):nearest=max(nearest,float(np.max(dd[gg])))
    if not len(pts):
        gap=math.acos(np.clip(nearest,-1,1))-alpha
        return {'region':None,'intersection':'outside-estimated-calibrated-support' if gap>.03 else 'boundary-unresolved','angularGapDegrees':math.degrees(gap),'calibratedSupport':b.tolist(),'partialCalibration':alternate(cam),'visibility':'not established'}
    lo=np.maximum(0,pts.min(axis=0)-pad);hi=np.minimum(1,pts.max(axis=0)+pad)
    # Padding may extend beyond measured support as image context, not claims of projection.
    if np.any(hi<=lo):raise ValueError('degenerate crop')
    return {**projection,'region':np.r_[lo,hi].tolist(),'intersection':'sampled-calibrated-ray-cone','calibratedSupport':b.tolist(),'padNativePx':pad_native,
            'partialCalibration':alternate(cam),'coneSamples':len(cone),'calibratedDomainSamples':int(good.sum()),'rayWitnesses':len(pts),
            'visibility':'possible line of sight; occlusion not tested','centerInCalibratedImage':center_valid,'centerNormalized':center_uv[0].tolist() if center_valid else None}

def projection_snapshot(state,now=None,*,room=None):
    """Freeze numeric projection inputs once. Never reads pixels or reserves media."""
    state=Path(state);now=time.time() if now is None else float(now)
    if room is None:room=read(state/'station-room.json')
    trPath=state/'calibration/reference-display-transform.json'
    trBytes=trPath.read_bytes();tr=json.loads(trBytes.decode('utf-8-sig'));B=np.asarray(tr['basis'],float)
    trHash=hashlib.sha256(trBytes).hexdigest()
    if B.shape!=(3,3) or not np.isfinite(B).all() or not np.allclose(B.T@B,np.eye(3),atol=1e-3):raise ValueError('invalid world reference basis')
    guard=optional(state/'camera-registration-validity.json');cameraAuthority=optional(state/'camera-calibration-status.json')
    cameras=[];excluded=[];seen=set()
    # Registered source IDs come from the actual current room camera registry, not fixed names.
    for item in room.get('cameras',[]):
        source=item.get('id')
        if not isinstance(source,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',source) or source in seen:continue
        seen.add(source)
        try:
            regPath=state/'calibration'/f'{source}-registration.json'
            data=regPath.read_bytes();regHash=hashlib.sha256(data).hexdigest();reg=json.loads(data.decode('utf-8-sig'))
            from enrolled_view import fixed,authority
            if fixed(state,source,reg):
                lens=reg['lensCalibration'];rg=reg.get('registeredAt')
                if not (lens.get('validated')and rg and reg.get('mapFrameSha256')==trHash):
                    raise ValueError('fixed optics missing or outside current map')
                record=authority(state,source,data,trHash,now=now)or{}
                at=stamp(record.get('observedAt'))
                current=bool(at is not None and -.25<=now-at<=2)
                info=dict(source=source,registrationGeneration=rg,registrationSha256=regHash,lensEpoch=lens['epoch'],
                    geometryStatus='independent-camera-authority' if current else 'last-known-calibration-only',
                    eligibleForCurrentCrop=current,validForPoseGeometry=False,cameraAuthorityObservedAt=record.get('observedAt'),
                    reason='fixed optics acknowledged, exact packet required' if current else 'fresh independent fixed optics acknowledgment unavailable',
                    currentOpticalEpochMatches=bool(record),opticalKind=reg['opticalModel']['kind'],
                    frameReceiptAtPlanning=dict(observedAt=record.get('observedAt'),sha256=record.get('frameSha256'),
                        width=record.get('frameWidth'),height=record.get('frameHeight'),fresh=current),
                    calibrationHeldoutCount=reg.get('heldout'),calibrationP90NativePx=reg.get('p90_reprojection_px'))
                if sha(regPath)!=regHash:raise ValueError('optical state changed during planning')
                cameras.append((info,reg));continue
            epoch=optional(state/f'camera-lens-epoch-{source}.json');raw=optional(state/'segmentation-input'/f'{source}.json')
            validity=current_validity(state,source,now,reg=reg,guarddoc=guard,scene=room)
            lens=reg.get('lensCalibration') or {}
            rg=reg.get('registeredAt');rawAt=stamp(raw.get('observedAt'));firstFresh=stamp(epoch.get('firstFreshFrameAt'))
            exactOptics=(epoch.get('phase')=='settled' and lens.get('validated') is True and epoch.get('epoch')==lens.get('epoch') and epoch.get('requestedMode')==lens.get('requestedMode') and epoch.get('readbackMode')==lens.get('reportedMode'))
            rawFresh=(raw.get('source')==source and rawAt is not None and -.5<=now-rawAt<=2 and firstFresh is not None and rawAt>=firstFresh)
            poseCurrent=bool(validity['validForWorldGeometry'] and exactOptics and rawFresh and raw.get('perceptionSuspended') is not True)
            independent=cameraAuthority.get('sources',{}).get(source,{})
            caAt=stamp(cameraAuthority.get('updatedAt'));caFrame=stamp(independent.get('observedAt'))
            cameraCurrent=bool(cameraAuthority.get('authority')=='independent-camera-registration' and cameraAuthority.get('schema')==1 and independent.get('state')=='registered' and independent.get('validCameraGeometry') is True and independent.get('registrationGeneration')==rg and independent.get('registrationSha256')==regHash and independent.get('lensEpoch')==lens.get('epoch') and caAt is not None and caFrame is not None and -.5<=now-caAt<=3.5 and -.5<=now-caFrame<=3.5 and exactOptics and rawFresh)
            current=poseCurrent or cameraCurrent
            info={'source':source,'registrationGeneration':rg,'registrationSha256':regHash,'lensEpoch':lens.get('epoch'),'requestedMode':lens.get('requestedMode'),
                  'geometryStatus':'independent-camera-authority' if cameraCurrent else 'current-authority' if poseCurrent else 'last-known-calibration-only','eligibleForCurrentCrop':current,'validForPoseGeometry':poseCurrent,'cameraAuthorityObservedAt':independent.get('observedAt') if cameraCurrent else None,
                  'reason':'fresh independent camera-only registration authority; verify captured exact frame separately' if cameraCurrent else validity['reason'] if current or not validity['validForWorldGeometry'] else ('perception suspended' if raw.get('perceptionSuspended') is True else 'exact current optical/frame witness missing'),
                  'currentOpticalEpochMatches':bool(exactOptics),'frameReceiptAtPlanning':{'observedAt':raw.get('observedAt'),'sha256':raw.get('sha256'),'width':raw.get('width'),'height':raw.get('height'),'fresh':bool(rawFresh)},
                  'calibrationHeldoutCount':reg.get('heldout'),'calibrationP90NativePx':reg.get('p90_reprojection_px')}
            if not lens.get('validated') or not rg:raise ValueError('no validated lens registration')
            if sha(regPath)!=regHash or optional(state/f'camera-lens-epoch-{source}.json')!=epoch:
                raise ValueError('optical state changed during planning')
            cameras.append((info,reg))
        except (OSError,ValueError,KeyError,TypeError) as error:
            excluded.append({'source':source,'intersection':'unknown','geometryStatus':'unavailable','eligibleForCurrentCrop':False,'reason':type(error).__name__})
    if sha(trPath)!=trHash:raise ValueError('map changed during planning')
    return {'basis':B,'profiles':cameras,'excluded':excluded,
            'units':tr.get('units',room.get('room',{}).get('units','unknown')),
            'mapReference':tr.get('reference'),'mapTransformSha256':trHash,
            'at':dt.datetime.fromtimestamp(now,dt.timezone.utc).isoformat(),
            'cameraRegistryCount':len(seen)}

def project_with_snapshot(snapshot,point,radius,*,require_center=False):
    """Pure per-sphere projection; the private snapshot itself never goes into a receipt."""
    P=np.asarray(point,float)
    if P.shape!=(3,) or not np.isfinite(P).all() or isinstance(radius,bool) or not math.isfinite(float(radius)) or float(radius)<=0:raise ValueError('finite station XYZ and positive radius required')
    radius=float(radius)
    cameras=[];excluded=list(snapshot['excluded'])
    for info,reg in snapshot['profiles']:
        source=info['source']
        try:
            result={**info,**sphere_crop(P,radius,reg,snapshot['basis'],require_center=require_center)}
            if result['region'] is None:excluded.append(result)
            else:cameras.append(result)
        except (OSError,ValueError,KeyError,TypeError) as error:
            excluded.append({'source':source,'intersection':'unknown','geometryStatus':'unavailable','eligibleForCurrentCrop':False,'reason':type(error).__name__})
    return {'schema':1,'point':P.tolist(),'radius':radius,'coordinateFrame':'station-display','units':snapshot['units'],
            'mapReference':snapshot['mapReference'],'mapTransformSha256':snapshot['mapTransformSha256'],'at':snapshot['at'],
            'cameraRegistryCount':snapshot['cameraRegistryCount'],'cameras':cameras,'excluded':excluded,
            'note':'Every registered camera assessed independently. Crop is estimated geometric sphere footprint plus measured-error padding, not proof of object visibility, and not metric scale. Unsupported fringe may remain unknown. Last-known calibration is not valid current spatial evidence.'}

def project_world_region(state,point,radius,now=None,*,require_center=False):
    snapshot=projection_snapshot(state,now)
    result=project_with_snapshot(snapshot,point,radius,require_center=require_center)
    if sha(Path(state)/'calibration/reference-display-transform.json')!=snapshot['mapTransformSha256']:
        raise ValueError('map changed during projection')
    return result

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--state',type=Path,required=True);p.add_argument('--point',nargs=3,type=float,required=True);p.add_argument('--radius',type=float,required=True);a=p.parse_args()
    print(json.dumps(project_world_region(a.state,a.point,a.radius),allow_nan=False))


