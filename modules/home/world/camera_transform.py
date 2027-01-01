"""Frame-qualified native SE(3) camera evidence from existing accepted calibration.
Uses SciPy RigidTransform; no optimizer, interpolation, new state store or metric claim.
"""
import hashlib,json
from pathlib import Path
import numpy as np
from scipy.spatial.transform import RigidTransform,Rotation

def sha(data):return hashlib.sha256(data).hexdigest()

def accepted_transform(root,source,registration_bytes):
    """Find the exact already-published registration quality receipt; no new acceptance rule."""
    base=Path(root)/'calibration';r=json.loads(registration_bytes);digest=sha(registration_bytes)
    try: ref_bytes=(base/'reference-display-transform.json').read_bytes(); ref=json.loads(ref_bytes); ref_sha=sha(ref_bytes)
    except (OSError,ValueError):return None
    folder=base/'correspondence-quality'/f'source-{source}'
    for path in folder.glob('promoted-*.json'):
        try:
            raw=path.read_bytes();q=json.loads(raw); publication=q.get('publishedRegistration') or {}; quality=q.get('quality') or {}
            if q.get('source')!=source or publication.get('sha256')!=digest or publication.get('generation')!=r.get('registeredAt') or quality.get('mapTransformSha256')!=ref_sha or not quality.get('landmarkIndexSha256'):continue
            B=np.asarray(ref['basis'],dtype=float); centre=np.asarray(ref['center'],dtype=float)
            cam_from_world=RigidTransform.from_components(np.asarray(r['t_world_to_camera'],dtype=float),Rotation.from_matrix(r['R_world_to_camera']))
            world_from_cam=cam_from_world.inv()
            display_from_world=RigidTransform.from_rotation(Rotation.from_matrix(B.T))*RigidTransform.from_translation(-centre)
            display_from_cam=display_from_world*world_from_cam
            # Numeric check existing legacy display frame; an unverified transform
            # stays absent, never changes current camera calibration validity.
            if not np.allclose(display_from_cam.translation,r['position_display'],rtol=0,atol=1e-8):continue
            def edge(transform,parent,child):
                t,rot=transform.as_components();return {'parentFrame':parent,'childFrame':child,'translation':t.tolist(),'quaternionXyzw':rot.as_quat().tolist(),'direction':'parent_from_child'}
            world='colmap-landmark-index:'+quality['landmarkIndexSha256']; display='reference-display:'+ref_sha; camera='camera-optical:'+source+':registration:'+r['registeredAt']
            return {'schema':1,'source':source,'registrationGeneration':r['registeredAt'],'registrationSha256':digest,'registrationQualitySha256':sha(raw),'sourceLandmarkIndexSha256':quality['landmarkIndexSha256'],'referenceDisplayTransformSha256':ref_sha,'units':ref.get('units','unscaled reconstruction units'),'metric':False,'provider':'scipy.spatial.transform.RigidTransform','worldFromCamera':edge(world_from_cam,world,camera),'displayFromWorld':edge(display_from_world,display,world),'displayFromCamera':edge(display_from_cam,display,camera)}
        except (OSError,ValueError,KeyError,TypeError,AttributeError):continue
    return None

def observation_transform(transform,meta):
    if not transform:return None
    observation=meta.get('observation') or {}
    return dict(transform,frameSha256=meta.get('sha256'),observedAt=meta.get('observedAt'),observationId=observation.get('observationId'),sourceTime=observation.get('sourceTime'),arrivalTime=observation.get('arrivalTime'),localClockWitness=(observation.get('quality') or {}).get('localClockWitness'),captureTime=observation.get('captureTime'),timeBasis='accepted registration observed at this existing frame receipt; not a shutter-time interpolation')

def display_camera_geometry(source,reg,registration_sha,authority,basis):
    """Existing world camera consumer: exact current receipt, otherwise prior geometry."""
    def fallback():return (np.asarray(reg['position_display'],dtype=float).tolist(),Rotation.from_matrix(np.asarray(basis).T@np.asarray(reg['R_world_to_camera']).T).as_quat().tolist(),None)
    row=authority.get('sources',{}).get(source,{})
    q=row.get('cameraTransform') or {}
    if row.get('validCameraGeometry') is not True or q.get('source')!=source or q.get('registrationSha256')!=registration_sha or q.get('registrationGeneration')!=reg.get('registeredAt') or q.get('frameSha256')!=row.get('frameSha256'):return fallback()
    try:
        edge=q['displayFromCamera']; world_to_display=Rotation.from_quat(q['displayFromWorld']['quaternionXyzw']).as_matrix()
        if not np.allclose(world_to_display,np.asarray(basis).T,rtol=0,atol=1e-8):return fallback()
        return edge['translation'],edge['quaternionXyzw'],q
    except (ValueError,KeyError,TypeError):return fallback()
