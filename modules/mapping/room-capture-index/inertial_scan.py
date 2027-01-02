"""Index aligned IMU samples and evaluate relative rotations against independently
localized frames. No integration of accelerometer into position or pretend exposure
timing. A rotation-only constraint is retained only after a held-out comparison."""
import bisect, json, math, statistics, sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
def read(p):return json.loads(p.read_bytes())
def timing_evidence(events):
    """Measure existing browser and transport timestamp observations, not exposure.

    Preview callback captureTime, preview mediaTime, recorder event time and
    encoded PTS are different paths. DeviceMotion is a high-level DOM event,
    not a timestamped hardware IMU sample. Four-timestamp exchanges describe
    the phone/owner transport clocks, not optical shutter synchronization.
    """
    def number(x):
        return type(x) in (int,float) and math.isfinite(x)
    def series(values):
        usable=[x for x in values if number(x)]
        # No crossing missing observations or reordering apparent duplicates.
        d=[b-a for a,b in zip(values,values[1:]) if number(a) and number(b)]
        positive=[x for x in d if x>0]
        return dict(samples=len(values),finite=len(usable),neighborPairs=len(d),
                    nonincreasing=sum(x<=0 for x in d),medianPositiveStepMs=statistics.median(positive) if positive else None,
                    largestPositiveStepMs=max(positive) if positive else None)
    def field(row,index):
        return row[index] if isinstance(row,list) and len(row)>index else None
    previews=[a for kind,_,a in events if kind=='preview']
    motions=[a for kind,_,a in events if kind=='motion']
    caps=[field(x,4) for x in previews]
    callbacks=[field(x,0) for x in previews]
    media=[field(x,1) for x in previews]
    offsets=[cb-c for cb,c in zip(callbacks,caps) if number(cb) and number(c)]
    delays=[x for x in offsets if x>=0]
    exchanges=[a for kind,_,a in events if kind=='clock']
    widths=[]; phone_wall_disagreements=[]; owner_wall_disagreements=[]
    for row in exchanges:
        if not isinstance(row,dict):continue
        keys=('t0','t3','w0','w3','boxIn','boxOut')
        if not all(number(row.get(k)) for k in keys):continue
        t0,t3,w0,w3,b0,b1=(row[k] for k in keys)
        # Four timestamps, RFC 5905 delay convention. No assumption about
        # symmetric paths and no mapping to exposure. Negative widths invalid.
        if t3<t0 or w3<w0 or b1<b0:continue
        phone_wall_disagreements.append(abs((w3-w0)-(t3-t0)))
        if number(row.get('boxElapsed')):
            owner_wall_disagreements.append(abs((b1-b0)-row['boxElapsed']))
        width=(w3-w0)-(b1-b0)
        if width>=0:widths.append(width)
    return dict(schema=1,previewCaptureTimestamp=series(caps),previewCallbackTimestamp=series(callbacks),
                previewMediaTimestamp=series([v*1000 if number(v) else None for v in media]),
                previewCaptureToCallback=dict(samples=len(offsets),negative=sum(x<0 for x in offsets),
                    medianNonnegativeMs=statistics.median(delays) if delays else None,maxNonnegativeMs=max(delays) if delays else None),
                motionEventTimestamp=series([field(x,0) for x in motions]),
                transportClock=dict(exchanges=len(exchanges),nonnegativeRoundTripBounds=len(widths),
                    minimumRoundTripBoundMs=min(widths) if widths else None,
                    medianRoundTripBoundMs=statistics.median(widths) if widths else None,
                    maxPhoneWallMonotonicDifferenceMs=max(phone_wall_disagreements) if phone_wall_disagreements else None,
                    maxOwnerWallMonotonicDifferenceMs=max(owner_wall_disagreements) if owner_wall_disagreements else None),
                clockBasis={'previewCaptureTimestamp':'browser-reported requestVideoFrameCallback captureTime',
                    'previewMediaTimestamp':'local HTMLVideoElement presentation time',
                    'motionEventTimestamp':'DeviceMotionEvent creation time; hardware acquisition not established',
                    'transportClock':'phone/owner four-timestamp exchange; no shutter timing'},
                exactRecordedFrameAssociation=False,hardwareImuSampleTimeVerified=False,
                exposureTimeVerified=False,commonCameraExposureClockVerified=False)

def record(folder,include_timing=False):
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
    result=(start,stop,orientation,motion)
    return (*result,timing_evidence(events)) if include_timing else result
def align(folder):
    selection=read(folder/'reconstruction/selection.json')
    start,stop,orient,motion,timing=record(folder,include_timing=True)
    if not orient or not motion or stop<=start:return dict(status='no-inertial-samples',orientationSamples=len(orient),motionSamples=len(motion),views=[],timingEvidence=timing)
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

    return dict(status='aligned-inertial',orientationSamples=len(orient),motionSamples=len(motion),mediaTimingResidualSeconds=span_residual,associationWindowMilliseconds=margin_ms,exposureTimeVerified=False,views=result,timingEvidence=timing)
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
