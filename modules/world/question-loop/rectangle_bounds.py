"""Necessary epipolar condition on *entire* recorded image rectangles.

Analytical enclosure, under the retained fixed broad-camera model. No grid,
chosen image feature, depth, or identity. A separation is conditional on that
model and those rectangles. A failure to separate is not a correspondence.
"""
from fractions import Fraction as Q
from pathlib import Path
from datetime import datetime
import hashlib
import itertools
import json
import math
import re
import sys

import numpy as np
from camera_lens import DIM, pixel_to_tangent


class Unavailable(ValueError):
    pass


def _dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def _cross(a,b):
    return tuple(a[i]*b[j]-a[j]*b[i] for i,j in ((1,2),(2,0),(0,1)))


def _det(a,b):
    return a[0]*b[1]-a[1]*b[0]


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _require_broad(reg):
    lens=reg['lensCalibration']
    if (reg.get('lensModel') is not None or lens['requestedMode']!=3 or lens['reportedMode']!=3
            or [reg['cx'],reg['cy']]!=(DIM/2).tolist()):
        raise Unavailable('unsupported-optical-profile')


def _radial_profile(reg,source,th):
    # Read the recorded model itself. A compatible view might come from any
    # device. Rotation and position are checked separately with the ray.
    optical=reg.get('opticalModel')
    if optical is None:
        _require_broad(reg)
        return
    if (optical.get('kind')!='pinhole-radial-v1' or optical.get('validated') is not True
            or reg.get('lensModel')is not None or reg.get('mapFrameSha256')!=th
            or (reg['lensCalibration'].get('activationEvidence')or{}).get('source')!=source
            or min(optical['width'],optical['height'],optical['focalPx'])<=0):
        raise Unavailable('unsupported-or-unverified-optical-profile')


def _profile(state,ray,th,basis):
    data=dict(ray)
    actual=data.pop('rayEvidenceSha256')
    encoded=json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    if _sha(encoded)!=actual or data['mapTransformSha256']!=th or data['geometryOnly'] is not True:
        raise Unavailable('ray-or-map-mismatch')
    c=ray['camera']; s=c['source']; h=c['registrationSha256']
    if (ray['source']!=s or not re.fullmatch('[A-Za-z0-9_-]{1,80}',s)
            or not re.fullmatch('[a-f0-9]{64}',h) or not re.fullmatch('[a-f0-9]{64}',c['frameSha256'])
            or c['alignment']['status']!='stable' or not c['registrationGeneration'] or not c['lensEpoch']):
        raise Unavailable('unverified-camera')
    if (ray.get('partialCalibration') is not False or not ray.get('sampleCount')
            or ray.get('validSamples')!=ray['sampleCount']):
        raise Unavailable('incomplete-calibration')
    base=Path(state)/'calibration'
    current=base/(s+'-registration.json')
    archive=base/'registration-history'/('source-'+s)/th/(h+'.json')
    for p in (current,archive):
        try:raw=p.read_bytes()
        except OSError:continue
        if _sha(raw)==h:break
    else:
        raise Unavailable('exact-registration-unavailable')
    reg=json.loads(raw);lens=reg['lensCalibration']
    if (reg['registeredAt']!=c['registrationGeneration'] or lens['validated'] is not True
            or lens['epoch']!=c['lensEpoch'] or lens.get('requestedMode')!=c.get('requestedMode')
            or lens.get('reportedMode')!=c.get('reportedMode')
            or (lens.get('activationEvidence') or {}).get('source',s)!=s
            or reg['position_display']!=ray['originXYZ']):
        raise Unavailable('registration-identity-mismatch')
    _radial_profile(reg,s,th)
    region=np.asarray(ray['region'],float)
    if (region.shape!=(4,) or not np.all((region>=0)&(region<=1))
            or not np.all(region[:2]<region[2:])):
        raise Unavailable('invalid-rectangle')
    R=np.asarray(reg['R_world_to_camera'],float)
    if R.shape!=(3,3) or not np.allclose(R.T@R,np.eye(3),rtol=0,atol=1e-6) or np.linalg.det(R)<=0:
        raise Unavailable('invalid-rotation')
    # The center is an integrity check only. It never bounds the field of rays.
    xy,ok=pixel_to_tangent([(region[:2]+region[2:])/2],reg)
    forward=np.r_[xy[0],1.]@R@basis
    if not ok[0] or not np.allclose(forward/np.linalg.norm(forward),ray['centerDirectionXYZ'],rtol=0,atol=1e-8):
        raise Unavailable('center-does-not-reproduce')
    return reg


def _theta_square_bracket(r2,k):
    # Compare squared quantities to avoid approximating the radial norm.
    cap=Q(38,25)  # 1.52, the existing broad optical domain.
    def radial2(theta):return theta**2*(1+k*theta**2)**2
    if 1+3*k*cap**2<=0 or r2>=radial2(cap):
        raise Unavailable('radial-domain-not-certified')
    lo,hi=Q(0),cap
    for _ in range(42):
        mid=(lo+hi)/2
        if radial2(mid)<r2:lo=mid
        else:hi=mid
    return lo**2,hi**2


def _cos_over_sinc(t2):
    # cos(theta) / sinc(theta) = theta / tan(theta), continuous at zero.
    # On [0,1.52] the tails alternate with strictly decreasing magnitudes.
    def series(offset):
        upper=sum((-t2)**j/math.factorial(2*j+offset) for j in range(9))
        lower=upper+(-t2)**9/math.factorial(18+offset)
        return lower,upper
    c0,c1=series(0);s0,s1=series(1)
    if c0<=0 or s0<=0:raise Unavailable('angular-enclosure-unstable')
    return c0/s1,c1/s0


def _outward(lo,hi):
    # Retain a conservative dyadic box and avoid very large rational matrices.
    unit=1<<40
    return Q(math.floor(lo*unit)-1,unit),Q(math.ceil(hi*unit)+1,unit)


def _inverse_radius_squared(r2,k):
    # Distorted radial pinhole. Solve u*(1+k*u)^2=r2 for squared tangent
    # radius u on the central, strictly increasing branch. Rational brackets
    # cover the full image rectangle, including its closest point to the axis.
    if k==0 or r2==0:return r2,r2
    lo=Q(0);hi=-1/(3*k) if k<0 else r2
    def projected(u):return u*(1+k*u)**2
    if k<0 and r2>=projected(hi):
        raise Unavailable('turning-point-in-radial-image')
    for _ in range(52):
        m=(lo+hi)/2
        if projected(m)<r2:lo=m
        else:hi=m
    return lo,hi


def _pinhole_box(model,left,top,right,bottom):
    w,h,f,cx,cy,k=map(Q,(model['width'],model['height'],model['focalPx'],
                         model['cx'],model['cy'],model['radialK1']))
    x=[(v*w-cx)/f for v in (left,right)]
    y=[(v*h-cy)/f for v in (top,bottom)]
    least=sum(max(0,a,-b)**2 for a,b in (x,y))
    most=sum(max(a*a,b*b) for a,b in (x,y))
    lo=_inverse_radius_squared(least,k)[0]
    hi=_inverse_radius_squared(most,k)[1]
    z=[1+k*lo,1+k*hi]
    # [xd,yd,1+k*u] is a positive multiple of the actual camera bearing.
    return _outward(*x),_outward(*y),_outward(min(z),max(z))


def _bearing_box(ray,reg,padded,*,all_branches=False):
    width,height=map(int,DIM)
    l,t,r,b=map(Q,ray['region'])
    if padded:
        dx,dy=map(Q,ray['paddingNativePx'])
        if dx<0 or dy<0:raise Unavailable('invalid-margin')
        l,t,r,b=max(0,l-dx/width),max(0,t-dy/height),min(1,r+dx/width),min(1,b+dy/height)
    if reg.get('opticalModel')is not None:
        return _pinhole_box(reg['opticalModel'],l,t,r,b)
    f,k,s=map(Q,(reg['f'],reg['k'],reg['stretch']))
    if f<=0 or not 0<=s<1:raise Unavailable('unsupported-side-warp')
    x0,x1=2*l-1,2*r-1
    if all_branches:
        from edge_geometry import horizontal_interval
        x=[u*width/(2*f) for u in horizontal_interval(x0,x1,s)]
    else:
        # Keep the stronger one-to-one requirement for uses such as a
        # particular floor-contact point or an individual image mask.
        if 3*s*max(x0*x0,x1*x1)>=1:
            raise Unavailable('fold-or-turning-point-in-rectangle')
        warp=lambda x:x-s*x**3
        if 3*s>1 and max(abs(warp(x0)),abs(warp(x1)))>=1-s:
            raise Unavailable('outer-inverse-also-possible')
        x=[warp(v)*width/(2*f) for v in (x0,x1)]
    y=[(v*height-Q(reg['cy']))/f for v in (t,b)]
    lo=sum(max(0,a,-b)**2 for a,b in (x,y))
    hi=sum(max(a*a,b*b) for a,b in (x,y))
    tl=_theta_square_bracket(lo,k)[0];th=_theta_square_bracket(hi,k)[1]
    factors=[1+k*tl,1+k*th]
    # z=(1+k theta^2) * theta/tan(theta). The second factor decreases.
    z0=min(factors)*_cos_over_sinc(th)[0]
    z1=max(factors)*_cos_over_sinc(tl)[1]
    return _outward(*x),_outward(*y),_outward(z0,z1)


def _project(box,reg,B,e1,e2):
    # Exact dot products of the outer cuboid, not sampled pixels.
    def transform(e):
        world=[_dot(row,e) for row in B]
        return [_dot(tuple(map(Q,row)),world) for row in reg['R_world_to_camera']]
    a,b=transform(e1),transform(e2)
    return [(_dot(p,a),_dot(p,b)) for p in itertools.product(*box)]


def _arc(vectors):
    """Extreme rays of a strict open semicircle, found without angle wrapping."""
    for start in vectors:
        if not all(_det(start,v)>0 or (_det(start,v)==0 and _dot(start,v)>0) for v in vectors):
            continue
        end=start
        for v in vectors:
            if _det(end,v)>0:end=v
        return start,end
    return None  # Projected envelope may contain the origin, even on an edge.


def _report_arc(arc,length_ratio):
    # The exact basis vectors are perpendicular and differ in length by |baseline|.
    def angle(v):
        return math.degrees(math.atan2(float(v[1])/length_ratio,float(v[0])))%360
    a,b=map(angle,arc)
    return {'startDeg':a,'endDeg':b,'wrapsZero':b<a}


def _one(rays,regs,B,e1,e2,length,padded):
    polygons=[];intervals=[];unresolved=[]
    for which,(ray,reg) in enumerate(zip(rays,regs)):
        try:
            polygon=_project(_bearing_box(ray,reg,padded,all_branches=True),reg,B,e1,e2)
        except Unavailable as exc:
            unresolved.append({'input':which,'reason':str(exc)})
            continue
        arc=_arc(polygon)
        if arc is None:
            unresolved.append({'input':which,'reason':'epipole-not-excluded'})
            continue
        polygons.append(polygon);intervals.append(_report_arc(arc,length))
    if unresolved:
        return {'status':'indeterminate','issues':unresolved}
    # A and -B in one strict open half-plane proves the two conical
    # hulls share no bearing. Equality and tangencies never qualify.
    separate=_arc(polygons[0]+[(-x,-y) for x,y in polygons[1]]) is not None
    detail={'status':'separated-under-model' if separate else 'not-separated','arcs':intervals}
    if separate:
        a,b=intervals
        # For display only. Never use floating angle differences to decide.
        detail['approximateGapDeg']=min((b['startDeg']-a['endDeg'])%360,
                                        (a['startDeg']-b['endDeg'])%360)
    return detail


def rectangular_support(state,primary,peer,map_hash):
    """Inspect two immutable, already authorized rays. Never chooses a point or depth."""
    out={'schema':1,'identityVerified':False,'synchronizedExposureVerified':False,
         'note':'Necessary azimuth condition for a common point under the recorded calibration only. The search margins are heuristic. Separation does not establish different identities. Nonseparation does not establish a match. No depth assigned.'}
    try:
        rays=(primary,peer)
        transform=Path(state)/'calibration/reference-display-transform.json'
        raw=transform.read_bytes()
        if _sha(raw)!=map_hash:raise Unavailable('display-map-changed')
        basis=json.loads(raw)['basis']
        matrix=np.asarray(basis,dtype=float)
        if matrix.shape!=(3,3) or not np.allclose(matrix.T@matrix,np.eye(3),atol=1e-6,rtol=0):
            raise Unavailable('invalid-display-basis')
        if primary['source']==peer['source']:raise Unavailable('same-source')
        times=[datetime.fromisoformat(r['camera']['observedAt'].replace('Z','+00:00')) for r in rays]
        if any(t.tzinfo is None for t in times):raise Unavailable('unverified-receiver-time')
        out['receiverSeparationSeconds']=abs((times[0]-times[1]).total_seconds())
        regs=[_profile(state,r,map_hash,matrix) for r in rays]
        origins=[list(map(Q,r['originXYZ'])) for r in rays]
        base=[b-a for a,b in zip(*origins)]
        length=math.sqrt(float(_dot(base,base)))
        tol=math.sqrt(sys.float_info.epsilon)
        if length<=tol*max(math.hypot(*o) for o in origins):
            raise Unavailable('insufficient-baseline')
        # Reference on the first recorded central azimuth. This choice is only
        # for reading the angular intervals. Cross products are exact rationals.
        center=list(map(Q,primary['centerDirectionXYZ']))
        e1=_cross(base,_cross(center,base));e2=_cross(base,e1)
        if math.hypot(*e1)<=tol*length**2:raise Unavailable('axis-near-epipole')
        B=[tuple(map(Q,row)) for row in basis]
        pair={label:_one(rays,regs,B,e1,e2,length,padded) for label,padded in
              (('rectangle',False),('withRecordedPadding',True))}
        if _sha(transform.read_bytes())!=map_hash:raise Unavailable('display-map-changed')
        out.update(pair)
        from shared_volume import enclose
        for key,padded in (('rectangle',False),('withRecordedPadding',True)):
            part=out[key]
            if part['status']=='separated-under-model':
                part['commonPoint']={'status':'disjoint-under-model'}
                continue
            try:
                boxes=[_bearing_box(r,g,padded,all_branches=True)for r,g in zip(rays,regs)]
                part['commonPoint']=enclose(rays,regs,B,boxes)
            except (Unavailable,ValueError,ArithmeticError):
                part['commonPoint']={'status':'indeterminate'}
        out['boundMeaning']='If the same physical point appears in both regions, it must lie within these Station XYZ limits in unscaled map units under the recorded models. A nonempty bound does not show a point exists or locate the object. The padded version includes heuristic search margins.'
        out['status']=pair['withRecordedPadding']['status']
        out['azimuth']='Counterclockwise degrees modulo 360 about the camera baseline, relative to the primary center direction. Reported angles are approximate.'
    except Unavailable as exc:
        out.update(status='indeterminate',reason=str(exc))
    except (OSError,KeyError,ValueError,TypeError,ArithmeticError,AttributeError,IndexError):
        out.update(status='indeterminate',reason='incomplete-or-inconsistent-geometry')
    return out
