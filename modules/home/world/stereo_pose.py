"""Room-absolute observed joint rays. Receiver-arrival pairing, not exposure sync."""
import datetime as dt
import numpy as np
try:
    from .camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv
except ImportError:
    from camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv

NAMES={0:'head',11:'left_0',13:'left_1',15:'left_2',12:'right_0',14:'right_1',16:'right_2',23:'left_leg_0',25:'left_leg_1',27:'left_leg_2',31:'left_leg_3',24:'right_leg_0',26:'right_leg_1',28:'right_leg_2',32:'right_leg_3'}
BONES=((11,13),(13,15),(12,14),(14,16),(23,25),(25,27),(27,31),(24,26),(26,28),(28,32))
def bearing(l,cam,B,R):
    if min(l.get('visibility') or 0,l.get('presence') or 0)<.5:return None
    x,y=l['x'],l['y']
    if not (0<=x<=1 and 0<=y<=1):return None
    if uses_shared_projection(cam):
        q=ray_one([x,y],cam)
        if q is None:return None
        q=(R.T@q)@B;return q/np.linalg.norm(q)
    v=np.array([x*1920-cam['cx'],y*1080-cam['cy']])/cam['f'];v[0]*=1-cam.get('stretch',0)*min((v[0]*cam['f']/960)**2,1)
    r=np.linalg.norm(v);theta=r
    for _ in range(10):
        derivative=1+3*cam['k']*theta**2
        if abs(derivative)<1e-8:return None
        theta-=(theta+cam['k']*theta**3-r)/derivative
    if not 0<=theta<1.52 or abs(theta+cam['k']*theta**3-r)>1e-5:return None
    xy=v*np.tan(theta)/max(r,1e-8);q=(R.T@np.array([xy[0],xy[1],1.]))@B
    return q/np.linalg.norm(q)

def residual(point,direction,cam,B,R):
    # Same undistorted focal-pixel residual used by calibrated PnP, not an exact physical lens model.
    p=(point-np.array(cam['position_display']))@B.T@R.T;v=direction@B.T@R.T
    if p[2]<=.01 or v[2]<=.01:return float('inf')
    if uses_shared_projection(cam):
        a=pixel_one(p,cam);b=pixel_one(v,cam)
        return float(np.linalg.norm((a-b)*[1920,1080])) if a is not None and b is not None else float('inf')
    return float(np.linalg.norm(p[:2]/p[2]-v[:2]/v[2])*cam['f'])

def rig_points(points,n,d):
    core=(11,12,23,24)
    if not all(k in points for k in core):return None
    pelvis=(points[23]+points[24])*.5;neck=(points[11]+points[12])*.5;torso=np.linalg.norm(neck-pelvis);shoulder=np.linalg.norm(points[11]-points[12]);hip=np.linalg.norm(points[23]-points[24]);height=float(n@pelvis+d)
    if not (0.35<torso<1.75 and .22<shoulder<1.4 and .12<hip<1.15 and .25<height<3.3 and .25<shoulder/torso<1.45):return None
    # Reject impossible independent distal joints; don't pull evidence into imaginary locations.
    points=dict(points)
    for a,b in BONES:
        if a not in points or b not in points:
            if b in points:points.pop(b)
            continue
        length=np.linalg.norm(points[a]-points[b]);maximum=1.55*torso if b not in (31,32) else .9*torso
        if length>maximum or length<.055*torso:points.pop(b)
    if 0 in points and not .10*torso<np.linalg.norm(points[0]-neck)<1.25*torso:points.pop(0)
    for k in (27,28,31,32):
        if k in points and n@points[k]+d<-.27:points.pop(k)
    if len(points)<5:return None
    joints={NAMES[k]:v.tolist() for k,v in points.items()};joints.update(pelvis=pelvis.tolist(),neck=neck.tolist(),spine=((pelvis+neck)*.5).tolist())
    return joints,pelvis-height*n,height,points

def covariance_evidence(point,rays,cameras,confidence,err,gap,skew):
    # Approximate bearing-ray information with calibrated focal-pixel error and arrival skew.
    # Conservative floor accounts for approximate SuperView and unknown exact exposure time.
    information=np.zeros((3,3));I=np.eye(3)
    for u,c in zip(rays,cameras):
        distance=np.linalg.norm(point-np.array(c['position_display']));sigma=max(.045, distance*max(3.,err)/c['f']*(1.3+.8*(1-confidence)),.5*gap)+skew*.65
        information+=(I-np.outer(u,u))/(sigma*sigma)
    covariance=np.linalg.inv(information+I/.9**2)+I*.025**2
    return {'covarianceXYZ':covariance.tolist(),'minimumConfidence':float(confidence),'maxReprojectionPx':float(err),'raySeparationRoomUnits':float(gap),'method':'two calibrated bearing rays; approximate camera and arrival uncertainty'}

def stereo(a,b,B,n,d,lo,hi):
    if not (a.get('_registrationMatched') and b.get('_registrationMatched')):return None
    ta,tb=[dt.datetime.fromisoformat(t['observedAt']) for t in (a,b)];skew=abs((ta-tb).total_seconds())
    if skew>.18:return None
    ca,cb=a['_camera'],b['_camera'];ra,rb=[np.array(c['R_world_to_camera']) for c in (ca,cb)];C1,C2=[np.array(c['position_display']) for c in (ca,cb)];baseline=C2-C1;points={};errors={};evidence={}
    for k in NAMES:
        u=bearing(a['_pose'][k],ca,B,ra);v=bearing(b['_pose'][k],cb,B,rb)
        if u is None or v is None or abs(u@v)>.985:continue
        z=np.linalg.lstsq(np.array([u,-v]).T,baseline,rcond=None)[0]
        if min(z)<=0:continue
        x,y=C1+z[0]*u,C2+z[1]*v;point=(x+y)*.5;gap=float(np.linalg.norm(x-y));err=max(residual(point,u,ca,B,ra),residual(point,v,cb,B,rb))
        if gap<=.45 and err<=24:
            points[k]=point;errors[k]=err;confidence=min(min(q['_pose'][k].get('visibility') or 0,q['_pose'][k].get('presence') or 0) for q in (a,b));evidence[NAMES[k]]=covariance_evidence(point,(u,v),(ca,cb),confidence,err,gap,skew)
    r=rig_points(points,n,d)
    if not r:return None
    joints,pos,height,points=r
    if np.any(pos[[0,2]]<lo-1.5) or np.any(pos[[0,2]]>hi+1.5):return None
    err=[errors[k] for k in points];stamp=min(ta,tb).isoformat();return {'position':pos.tolist(),'rootHeight':height,'partialLocalization':False,'quality':'two-view triangulated observed joints; receiver-arrival aligned', 'rigPose':{'space':'room-absolute, two-view triangulated','observedAt':stamp,'joints':joints,'matchedJoints':len(points),'medianReprojectionPx':float(np.median(err)),'maxReprojectionPx':max(err),'arrivalSkewMs':round(skew*1000,1),'sourceObservationIds':[a['observationId'],b['observationId']],'registrationGenerations':[ca.get('registeredAt'),cb.get('registeredAt')],'sourceRegistration':{a.get('source','living'):ca.get('registeredAt'),b.get('source','kitchen'):cb.get('registeredAt')},'jointEvidence':{NAMES[k]:evidence[NAMES[k]] for k in points},'timeBasis':'receiver_arrival'}}

def single(pose,cam,B,R,pos,n,d,stamp,source=None):
    # The vertical plane through an evidence-backed ground estimate preserves image joint rays.
    # Relative limb depth is unobservable from this one view; never describe it as stereo.
    C=np.array(cam['position_display']);normal=C-pos;normal=normal-n*(n@normal);length=np.linalg.norm(normal)
    if length<.1:return None
    normal/=length;points={};evidence={}
    for k in NAMES:
        u=bearing(pose[k],cam,B,R)
        if u is None:continue
        denom=normal@u
        if abs(denom)<.05:continue
        depth=(normal@(pos-C))/denom
        if depth<=0:continue
        points[k]=C+depth*u;confidence=min(pose[k].get('visibility') or 0,pose[k].get('presence') or 0);perp=max(.065,depth*4./cam['f']*(1.4+.8*(1-confidence)));outer=np.outer(u,u);covariance=perp**2*(np.eye(3)-outer)+.82**2*outer;evidence[NAMES[k]]={'covarianceXYZ':covariance.tolist(),'minimumConfidence':float(confidence),'method':'one observed bearing; depth provisional and highly uncertain'}
    r=rig_points(points,n,d)
    if not r:return None
    joints,_,height,points=r
    return {'space':'room-absolute, single-view provisional depth','observedAt':stamp,'joints':joints,'matchedJoints':len(points),'timeBasis':'receiver_arrival','depthMethod':'image rays intersect vertical plane through estimated floor position','sourceRegistration':{source:cam.get('registeredAt')} if source else {},'jointEvidence':{NAMES[k]:evidence[NAMES[k]] for k in points}}
