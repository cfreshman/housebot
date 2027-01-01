"""Anonymous, query-local comparisons of recorded shoulder and hip landmarks."""
from bisect import bisect_left
from collections import Counter,defaultdict
from itertools import combinations
from contextlib import closing
import json,math,sqlite3,hashlib
from pathlib import Path
import numpy as np
import endpoint_motion
import sample_lineage as sl
import frame_timeline as ft

BASIS=('Candidate geometry from two separately timed images. Closest receiver times do not '
       'establish simultaneous exposure, identity, movement, visibility between frames or occupancy. '
       'Center estimates assume matching shoulders and hips. Errors use four rays per camera. '
       'Map units come from the recorded transform. A smaller discrepancy is not a confidence score.')
JOINTS=(11,12,23,24)

def _angles(left,right,baseline):
    """Distances to opposite epipolar planes on unit bearings, plus closest points on lines."""
    def dot(p,q):return np.sum(p*q,axis=1)
    def norm(p):return np.linalg.norm(p,axis=1)
    cos=dot(left,right)
    ll=np.cross(left,baseline);rr=np.cross(right,baseline)
    den=1-cos*cos
    if min(norm(ll).min(),norm(rr).min(),den.min())<=1.e-10:return None
    residual=np.stack([np.abs(dot(rr,left))/norm(rr),np.abs(dot(ll,right))/norm(ll)])
    epipolar=np.degrees(np.arcsin(np.clip(residual,0.,1.))).mean(axis=0)
    p,q=dot(left,baseline),dot(right,baseline)
    a=(p-cos*q)/den;b=(cos*p-q)/den
    one=left*a[:,None];two=right*b[:,None]+baseline
    gap=norm(one-two)
    angle=np.degrees(np.arccos(np.clip(np.abs(cos),0.,1.)))
    return epipolar,angle,gap,(one+two)/2,bool(np.all(a>0) and np.all(b>0))

def discrepancy(a,b):
    base=b['origin']-a['origin']
    value=_angles(a['directions'],b['directions'],base)
    if value is None:return dict(status='degenerate-rays')
    error,angle,gap,mid,forward=value
    result=dict(medianEpipolarDeg=round(float(np.median(error)),5),
                minCrossingDeg=round(float(min(angle)),5),
                medianRayMiss=round(float(np.median(gap)),6),largestRayMiss=round(float(max(gap)),6))
    if not forward:return dict(**result,status='behind-camera')
    # Mean of the four closest-line midpoints. Never infer a body height or floor contact.
    location=a['origin']+mid.mean(axis=0)
    torso=np.linalg.norm(mid[:2].mean(axis=0)-mid[2:].mean(axis=0))
    result.update(status='conditional',candidateCenterXYZ=np.round(location,6).tolist(),shoulderToHip=round(float(torso),6),
        shoulderCenterXYZ=np.round(a['origin']+mid[:2].mean(axis=0),8).tolist(),
        hipCenterXYZ=np.round(a['origin']+mid[2:].mean(axis=0),8).tolist())
    if torso>1.e-9:result['maxMissInTorsoLengths']=round(float(max(gap)/torso),4)
    return result

def _exact(state,source,frame,pose):
    from sensor_archive import metadata
    tm=sl.us(frame['observedAt'])/1e6
    matches=[m for _,m in metadata(state,source,tm-.000001,tm+.000001,'video-frame')
             if m.get('observedAt')==frame['observedAt'] and m.get('source')==source
             and m.get('sha256')==frame['parentSha256'] and ft.identity(m)==ft.identity(pose)]
    if len(matches)!=1:return None
    m=matches[0];c=m.get('historicalCalibration')or{};reg=c.get('registration')or{}
    generation=m.get('registrationGeneration');epoch=m.get('lensEpoch')
    if not (m.get('worldGeometryEligible')is True and generation and epoch
        and ft.registered(m,pose) and c.get('authorityObservedAt')==m['observedAt']
        and generation==c.get('expectedGeneration')==reg.get('registeredAt')
        and epoch==c.get('lensEpoch')==(reg.get('lensCalibration')or{}).get('epoch')
        and c.get('mapTransformSha256')and c.get('registrationSha256')and c.get('units')
        and [m.get('width'),m.get('height')]==[pose.get('frame_width'),pose.get('frame_height')]):return None
    return c

def _snapshot(db,state,src,f):
    from spatial_query import rays
    row=db.execute("SELECT observed_at,payload FROM observations WHERE id=? AND kind='pose' AND source=?",
       (f['poseObservationId'],src)).fetchone()
    if not row or row[0]!=f['observedAt']:return None
    p=json.loads(row[1]);cam=p.get('camera_motion')or{}
    if not (cam.get('authority')=='independent-camera-registration' and ft.identity(p)
       and cam.get('observedAt')==row[0] and f['parentSha256']
       and cam.get('snapshotSha256')==f['parentSha256']==p.get('brokerFrameSha256')):return None
    cal=_exact(state,src,f,p)
    if not cal:return None
    reg=cal['registration'];B=np.array(cal['mapBasis'],float);center=np.array(reg['position_display'],float)
    if B.shape!=(3,3)or not np.allclose(B@B.T,np.eye(3),atol=.001)or center.shape!=(3,)or not np.isfinite(center).all():return None
    accepted=ft.centers(p);bodies=[]
    for i,(label,pose) in enumerate(zip(p.get('pose_track_ids')or[],p.get('poses')or[])):
        if label not in accepted:continue
        d,ok=rays(np.array([[pose[j]['x'],pose[j]['y']]for j in JOINTS]),reg,B)
        norms=np.linalg.norm(d,axis=1)
        if all(ok)and np.isfinite(d).all()and np.allclose(norms,1,atol=.001):
            bodies.append(dict(origin=center,directions=d/norms[:,None],index=i,localTrack=label))
    if not bodies:return None
    item=dict(source=src,observedAt=row[0],imageIds=f['imageIds'],parentSha256=f['parentSha256'],
       poseObservationId=f['poseObservationId'],payloadSha256=hashlib.sha256(row[1].encode()if isinstance(row[1],str)else row[1]).hexdigest(),
       registrationSha256=cal['registrationSha256'],registrationGeneration=cal['expectedGeneration'],
       calibrationP90NativePx=reg.get('p90_reprojection_px'),mapTransformSha256=cal['mapTransformSha256'],units=cal['units'])
    return sl.us(row[0]),item,bodies

def _nearest(times,t):
    j=bisect_left(times,t)
    order=sorted((abs(times[i]-t),i)for i in (j-1,j)if 0<=i<len(times))
    if not order or (len(order)>1 and order[0][0]==order[1][0]):return None
    i=order[0][1]
    if i+1<len(times)and times[i]==times[i+1] or i>0 and times[i]==times[i-1]:return None
    return i

def _compare(src,dst,records):
    left,right=records[src],records[dst];pairs=[];frames=[];stats=Counter()
    ts=[x[0]for x in left];us=[x[0]for x in right]
    for i,(t,f,people)in enumerate(left):
        j=_nearest(us,t)
        if j is None or _nearest(ts,us[j])!=i:continue
        s,g,others=right[j]
        if not people or not others:continue
        if f['mapTransformSha256']!=g['mapTransformSha256'] or f['units']!=g['units']:continue
        k=len(frames);frames.extend([f,g])
        for one in people:
            for two in others:
                result=discrepancy(one,two)
                stats[result['status']]+=1
                pairs.append(dict(frames=[k,k+1],poseIndices=[one['index'],two['index']],
                    localTracks=[one['localTrack'],two['localTrack']],alternatives=len(people)*len(others),receiverDeltaMs=(s-t)/1000,**result))
    if not pairs:return None
    parents=list(dict.fromkeys(i for f in frames for i in f['imageIds']))
    return dict(scope=[src,dst],mode='cross-view-geometry',
        data=dict(source=None,frames=frames,pairs=pairs,summary=dict(stats),parents=parents),
        counts=dict(pairedTimes=len(frames)//2,conditional=stats['conditional']))

def comparisons(state,measurements):
    """Match neighboring observations first, regardless of the quality of their poses."""
    selected={r['source']:r for r in measurements}
    if len(selected)<2:return []
    data=defaultdict(list)
    path=Path(state)/'observations.sqlite'
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1))as db:
        db.execute('pragma query_only=on');db.execute('begin')
        for src,trace in selected.items():
            for f in trace['frames']:
                item=None
                if f.get('pose')=='torsoProposal' and f.get('registrationMatched'):
                    try:item=_snapshot(db,state,src,f)
                    except (KeyError,TypeError,ValueError,IndexError,OverflowError,OSError):item=None
                data[src].append(item or (sl.us(f['observedAt']),None,None))
    return [endpoint_motion.track_changes(trace,selected) for x,y in combinations(sorted(data),2) if (trace:=_compare(x,y,data))]

def describe(trace):
    pairs=trace['data']['pairs']
    answer=dict(mode=trace['mode'],cameras=trace['scope'],pairs=len(pairs),**trace['counts'])
    candidates=[(i,p)for i,p in enumerate(pairs)if p['status']=='conditional']
    if candidates:
        i,best=min(candidates,key=lambda x:x[1]['medianEpipolarDeg'])
        left,right=[trace['data']['frames'][j]for j in best['frames']]
        answer['closestAngularFit']=dict(pairIndex=i,units=left['units'],observedAt=[left['observedAt'],right['observedAt']],
            imageIds=[left['imageIds'][0],right['imageIds'][0]],
            mapTransformSha256=left['mapTransformSha256'],**best)
    if trace['data'].get('displacements'):
        answer['selectedDisplacement']=endpoint_motion.representative(trace['data']['displacements'])
        answer['motionBasis']=endpoint_motion.NOTE
    return answer
