"""Conditional point-range bounds in scan units. No claim of shared identity, time or depth."""
import math
import sys
from datetime import datetime


def _time(receipt):
    try:
        stamp=(receipt.get('camera') or {}).get('observedAt')
        t=datetime.fromisoformat(stamp.replace('Z','+00:00'))
        return t.timestamp() if t.tzinfo else None
    except (AttributeError,TypeError,ValueError,OverflowError,OSError):
        return None


def _angle(x,y):
    return math.atan2(math.hypot(x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]),
                      math.fsum(a*b for a,b in zip(x,y)))


def conditional_range(primary,peer,requested):
    """Outer bound for one point inside BOTH supplied cones, dropping azimuth constraints.

    Let A, B be internal angles at the primary and peer origins. The baseline
    has length L. By the sine law the primary range is L sin(B)/sin(A+B).
    Its B derivative has sign sin(A), nonnegative in any feasible triangle.
    At fixed B, the greatest denominator occurs nearest pi/2, the least at
    one endpoint. A+B approaching pi can leave the upper bound unbounded.
    Avoid strong claims at collinear and coincident degeneracies.
    """
    start,stop=map(float,requested)
    p,q=[list(map(float,r['originXYZ'])) for r in (primary,peer)]
    d=[b-a for a,b in zip(p,q)]
    length=math.hypot(*d)
    t1,t2=_time(primary),_time(peer)
    result={'baseline':length,
            'peerReceiverOffsetSeconds':round(t2-t1,6) if t1 is not None and t2 is not None else None,
            'receiverSeparationSeconds':round(abs(t2-t1),6) if t1 is not None and t2 is not None else None,
            'partialCalibration':bool(primary.get('partialCalibration') or peer.get('partialCalibration')),
            'identityVerified':False,'synchronizedExposureVerified':False,
            'condition':'Only if both recorded cones contain one common 3D point. The object could have moved or different features may have been observed. Neither matching identity nor unobstructed visibility is established.',
            'rangeMeaning':'Outer bound within the requested interval, in unscaled map units. It ignores azimuth and assumes the retained camera poses and sampled angular limits. Not a statistical confidence interval or object depth.'}
    tol=math.sqrt(sys.float_info.epsilon)
    if length<=tol:
        return dict(result,status='insufficient-baseline',interval=[start,stop])
    axis=[v/length for v in d]
    def angles(ray,baseline):
        center=_angle(list(map(float,ray['centerDirectionXYZ'])),baseline)
        width=math.radians(float(ray['halfAngleDegrees']))+tol
        return max(0.,center-width),min(math.pi,center+width)
    amin,amax=angles(primary,axis)
    bmin,bmax=angles(peer,[-u for u in axis])
    result['baselineAngleIntervalsDeg']=[[math.degrees(a),math.degrees(b)] for a,b in ((amin,amax),(bmin,bmax))]
    if amin+bmin>math.pi+tol:
        return dict(result,status='no-common-point-in-modeled-cones',interval=None)
    if amin+bmin>=math.pi-tol:
        return dict(result,status='degenerate',interval=[start,stop])
    nearest=max(amin+bmin,min(math.pi/2,amax+bmin))
    lower=0. if math.sin(nearest)<=tol or bmin==0 else length*math.sin(bmin)/math.sin(nearest)
    hi=stop
    if amax+bmax<math.pi-tol:
        denominator=min(math.sin(amin+bmax),math.sin(amax+bmax))
        if denominator>tol:
            hi=min(stop,length*math.sin(bmax)/denominator+tol*max(1.,stop))
    lo=max(start,lower-tol*max(1.,stop))
    if hi<lo:
        return dict(result,status='no-common-point-in-requested-interval',interval=None)
    return dict(result,status='conditional-outer-bound',interval=[lo,hi])
