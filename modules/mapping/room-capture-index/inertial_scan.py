"""Index aligned IMU samples and evaluate relative rotations against independently
localized frames. No integration of accelerometer into position or pretend exposure
timing. A rotation-only constraint is retained only after a held-out comparison."""
import bisect, json, math, statistics, sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
def read(p):return json.loads(p.read_bytes())
def record(folder):
    rows=[json.loads(line)['record'] for line in (folder/'timeline.jsonl').read_bytes().splitlines()]
    events=[e for row in rows for e in row['events']]
    start=next(e[2]['eventTime'] for e in events if e[0]=='recorder-start')
    stop=next(e[2]['eventTime'] for e in events if e[0]=='recorder-stop')
    orientation=[]; motion=[]
    def valid(v,n): return isinstance(v,list) and len(v)==n and all(isinstance(x,(float,int)) and math.isfinite(x) for x in v)
    for kind,_,data in events:
        if kind=='orientation' and valid(data[1:4],3):
            orientation.append((data[0],data[1:4]))
        if kind=='motion' and len(data)>4 and valid(data[4],3):
            motion.append((data[0],data[4],data[3] if valid(data[3],3) else None))
    orientation.sort();motion.sort()
    return start,stop,orientation,motion
def align(folder):
    selection=read(folder/'reconstruction/selection.json')
    start,stop,orient,motion=record(folder)
    if not orient or not motion or stop<=start:return dict(status='no-inertial-samples',orientationSamples=len(orient),motionSamples=len(motion),views=[])
    assert selection['summary']['complete']
    video_min=selection['summary']['firstPtsSeconds'];video_max=selection['summary']['lastPtsSeconds']
    # Clock assignment from recorder start plus media PTS; not verified optical
    # exposure timing. Widen the sampling neighborhood rather than claim exact sync.
    span_residual=abs((stop-start)/1000-(video_max-video_min))
    margin_ms=max(125,min(500,span_residual*1000+80))
    ot=[x[0] for x in orient];mt=[x[0] for x in motion]
    result=[]
    for v in selection['keyframes']:
        t=v['videoSeconds'];clock=start+t*1000
        k=bisect.bisect_left(ot,clock); nearest=min([i for i in [k-1,k] if 0<=i<len(orient)],key=lambda i:abs(ot[i]-clock))
        a=bisect.bisect_left(mt,clock-margin_ms);b=bisect.bisect_right(mt,clock+margin_ms)
        sample=motion[a:b]
        if not sample or abs(ot[nearest]-clock)>margin_ms:continue
        # DeviceOrientation alpha,beta,gamma uses intrinsic Z-X'-Y'' Euler angles.
        rot=Rotation.from_euler('ZXY',orient[nearest][1],degrees=True)
        gyro=np.asarray([x[1] for x in sample])
        g=np.asarray([x[2] for x in sample if x[2] is not None])
        angle=float(np.linalg.norm(gyro,axis=1).mean())
        grav=None if not len(g) else np.median(g,axis=0).tolist()
        result.append(dict(frame=v['index'],pts=v['pts'],videoSeconds=t,phoneClockMs=clock,orientationSampleAgeMs=abs(ot[nearest]-clock),rotationXYZW=rot.as_quat().tolist(),angularRateDegPerSecond=angle,gravityIncludingAcceleration=grav,detail=v['detail']))

    return dict(status='aligned-inertial',orientationSamples=len(orient),motionSamples=len(motion),mediaTimingResidualSeconds=span_residual,associationWindowMilliseconds=margin_ms,exposureTimeVerified=False,views=result)
def compare(folder,imu):
    f=folder/'reconstruction/camera-track.json'
    if not f.is_file():return {'status':'awaiting-visual-poses'}
    t=read(f)['track'];u={v['pts']:v for v in imu['views']}
    paired=[(r,u[r['pts']]) for r in t if r.get('position') is not None and r['pts'] in u and r.get('evidence',{}).get('rotation') is not None]
    if len(paired)<4:return {'status':'insufficient-independent-poses','paired':len(paired)}
    errors=[];pred=[];visual=[]
    # Relative angle is independent of global coordinate basis and camera/device
    # orientation extrinsics. No claim of absolute phone heading or 3D position.
    for (r1,u1),(r2,u2) in zip(paired,paired[1:]):
        if r2['t']-r1['t']>3:continue
        rvis=Rotation.from_matrix(np.asarray(r2['evidence']['rotation'])) * Rotation.from_matrix(np.asarray(r1['evidence']['rotation'])).inv()
        rimu=Rotation.from_quat(u2['rotationXYZW']) * Rotation.from_quat(u1['rotationXYZW']).inv()
        x,y=math.degrees(rimu.magnitude()),math.degrees(rvis.magnitude())
        pred.append(x);visual.append(y);errors.append(abs(x-y))
    return {'status':'rotation-agreement-measured','paired':len(paired),'relativePairs':len(errors),'medianAbsoluteDegrees':statistics.median(errors) if errors else None,'imuSpanDegrees':float(np.ptp(pred)) if pred else None,'visualSpanDegrees':float(np.ptp(visual)) if visual else None,'constraintAccepted':False}
if __name__=='__main__':
    folder=Path(sys.argv[1]);out=folder/'reconstruction'/'inertial-index.json'
    result=align(folder);result['validation']=compare(folder,result)
    tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps(result,allow_nan=False,indent=2));tmp.replace(out)
    views=result.pop('views');result['views']=len(views);result['medianAngularRateDegPerSecond']=statistics.median(x['angularRateDegPerSecond'] for x in views) if views else None
    print(json.dumps(result))
