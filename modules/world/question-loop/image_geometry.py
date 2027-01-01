"""Image coordinates and diagnostics only. Never grants optical authority or rewrites a ray."""
import hashlib
import json
import math
from pathlib import Path
import re

import numpy as np
from world_region import DIM, alternate, ambiguous_center, camera_points_to_uv, calibration_padding


def _matching_profile(state, camera, map_hash):
    source=camera.get('source')
    digest=camera.get('registrationSha256')
    if not (isinstance(source,str) and re.fullmatch('[A-Za-z0-9_-]{1,80}',source)
            and all(isinstance(s,str) and re.fullmatch('[a-f0-9]{64}',s) for s in (map_hash,digest))):
        return None
    root=Path(state)/'calibration'
    raw=(root/'reference-display-transform.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=map_hash:return None
    B=np.asarray(json.loads(raw)['basis'],float)
    archive=root/'registration-history'/('source-'+source)/map_hash/(digest+'.json')
    for p in (root/(source+'-registration.json'),archive):
        try:data=p.read_bytes()
        except OSError:continue
        if hashlib.sha256(data).hexdigest()!=digest:continue
        reg=json.loads(data)
        optics=reg.get('lensCalibration') or {}
        if (reg.get('registeredAt')==camera.get('registrationGeneration')
                and optics.get('validated') is True and optics.get('epoch')==camera.get('lensEpoch')):
            return reg,B
    return None


def describe_pixels(state,result):
    """Report pixel scale and inverse ambiguity outside the immutable ray evidence."""
    ray=result.get('rayEvidence') or result
    camera=ray.get('camera') or {}
    size=[camera.get('width'),camera.get('height')]
    info={'calibrationRaster':DIM.astype(int).tolist(),'space':'normalized parent frame'}
    if all(type(value) is int and value>0 for value in size):
        info['parentRaster']=size
        if ray.get('region') is not None:
            if 'paddingNativePx' in ray:
                margin=np.asarray(ray['paddingNativePx'],float)/DIM
            else:
                margin=calibration_padding(camera.get('calibrationP90NativePx'))
            info['requestedMarginParentPx']=(margin*size).tolist()
            info['marginMeaning']='Search margin before clipping. Registration residuals are focal-scaled and do not measure local image error.'
    try:
        match=_matching_profile(state,camera,result.get('mapTransformSha256'))
        if match is None:
            info['inverseCheck']='exact-registration-unavailable'
            return info
        reg,B=match
        if alternate(reg):
            info['inverseCheck']='alternate-warp-not-assessed'
            return info
        stretch=float(reg.get('stretch',0))
        if not 1/3<stretch<1:return info
        edge=1/math.sqrt(3*stretch)
        bounds=reg['cx']/DIM[0]+np.array([-.5,.5])*edge
        region=ray.get('region')
        uv=ray.get('uv')
        if region is not None:
            uv=np.asarray(region).reshape(2,2).mean(axis=0).tolist()
            if region[0]<bounds[0] or region[2]>bounds[1]:
                info['includesOuterBranch']=True
                info['centralHorizontalInterval']=bounds.tolist()
        direction=ray.get('centerDirectionXYZ') or (ray.get('rayCone') or {}).get('centerDirectionXYZ')
        if direction is None or uv is None:return info
        q=np.asarray(direction)@B.T@np.asarray(reg['R_world_to_camera']).T
        if q[2]<=0:return info
        primary,ok=camera_points_to_uv((q/q[2]).reshape(1,3),reg)
        if not ok[0]:return info
        choices=ambiguous_center(q,reg,primary[0]).get('centerProjection')
        if choices:
            info['sourceCenterNormalized']=uv
            info['modeledCenterPixelsNormalized']=choices['candidates']
            info['inverseCheck']='multiple-modeled-pixels'
            info['note']='The recorded center defines this ray. Both image positions fit the lens equation. Do not substitute a different image location.'
    except (OSError,TypeError,ValueError,KeyError,IndexError):
        info['inverseCheck']='unavailable'
    return info
