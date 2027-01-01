"""Read native pose-graph diagnostic against actual current accepted camera frame authority."""
from pathlib import Path
import argparse,hashlib,json,sys,math,datetime
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def ros2_evidence(t,q,authority_sha):
    # The actual receipt time is the only available time for this registration
    # snapshot. No shutter timestamp, sensor synchronization or metric claim.
    observed=datetime.datetime.fromisoformat(t['observedAt'].replace('Z','+00:00'))
    if observed.tzinfo is None:raise ValueError('unqualified observation time')
    delta=observed.astimezone(datetime.timezone.utc)-datetime.datetime(1970,1,1,tzinfo=datetime.timezone.utc)
    sec=delta.days*86400+delta.seconds;ns=delta.microseconds*1000
    if not -(2**31)<=sec<2**31:raise ValueError('observation time outside ROS Time range')
    stamp={'sec':sec,'nanosec':ns}
    original_frames={}
    def frame(original):
        # Explicit evidence namespace, stable and injective for source frames.
        name='housebot_nonmetric/'+original
        if not original or any(ch.isspace() for ch in original):raise ValueError('invalid original frame ID')
        original_frames[name]=original
        return name
    def message(e):
        if e['direction']!='parent_from_child':raise ValueError('unexpected transform direction')
        xyz=e['translation'];quat=e['quaternionXyzw']
        if len(xyz)!=3 or len(quat)!=4 or not all(math.isfinite(x) for x in xyz+quat) or abs(sum(x*x for x in quat)-1)>1e-8:raise ValueError('invalid existing transform')
        return {'header':{'stamp':stamp,'frame_id':frame(e['parentFrame'])},'child_frame_id':frame(e['childFrame']),'transform':{'translation':dict(zip(('x','y','z'),xyz)),'rotation':dict(zip(('x','y','z','w'),quat))}}
    a=t['displayFromWorld'];b=t['worldFromCamera'];c=t['displayFromCamera']
    if a['childFrame']!=b['parentFrame'] or a['parentFrame']!=c['parentFrame'] or b['childFrame']!=c['childFrame']:raise ValueError('existing frame edges disagree')
    if t.get('metric') is not False:raise ValueError('unexpected geometry units')
    def clock(x):
        if x is None:return None
        return {k:(str(v) if k in ('value','endValue') and v is not None else v) for k,v in x.items()}
    witness=t.get('localClockWitness')
    if witness:
        # Preserve exact integer nanoseconds across the JS JSON boundary.
        witness={k:(str(v) if isinstance(v,int) and not isinstance(v,bool) and (k.endswith('Ns') or k.endswith('Value')) else v) for k,v in witness.items()}
    return {'source':t['source'],'topic':'/housebot/evidence/nonmetric_observed_tf','messageType':'tf2_msgs/msg/TFMessage','message':{'transforms':[message(a),message(b)]},'provenance':{'scope':'nonmetric observed registration evidence; not standard live /tf, not a capture-time pose or simultaneous camera pair','originalFrames':original_frames,'metric':False,'units':t['units'],'isAuthoritative':False,'captureTime':({k:(str(v) if k.endswith('Ns') and v is not None else v) for k,v in t['captureTime'].items()} if t.get('captureTime') is not None else None),'headerStampBasis':'existing observedAt receipt UTC; not camera exposure','observedAt':t['observedAt'],'sourceTime':clock(t.get('sourceTime')),'arrivalTime':clock(t.get('arrivalTime')),'localClockWitness':witness,'observationId':t.get('observationId'),'currentObservationFrameSha256':t['frameSha256'],'registrationEvidenceFrameSha256':q['frameSha256'],'registrationSha256':t['registrationSha256'],'registrationGeneration':t['registrationGeneration'],'registrationQualitySha256':t['registrationQualitySha256'],'sourceAuthoritySnapshotSha256':authority_sha,'sourceLandmarkIndexSha256':t['sourceLandmarkIndexSha256'],'referenceDisplayTransformSha256':t['referenceDisplayTransformSha256'],'expectedComposedTransform':message(c)}}
def query(state,sources,source=None,representation=None):
    state=Path(state).resolve();base=state/'calibration';allowed=set(sources)
    authority_path=state/'camera-calibration-status.json'
    try:authority_bytes=authority_path.read_bytes();authority=json.loads(authority_bytes);authority_sha=hashlib.sha256(authority_bytes).hexdigest()
    except (OSError,ValueError):return {'status':'registration-authority-unavailable','sources':[]}
    if source is not None and source not in allowed:return {'status':'source-unavailable','sources':[]}
    results=[];refresh=[];ros=[]
    for name in sorted(allowed if source is None else {source}):
        current=(authority.get('sources') or {}).get(name,{})
        t=current.get('cameraTransform') or {}
        if current.get('validCameraGeometry') is not True or t.get('source')!=name or current.get('registrationSha256')!=t.get('registrationSha256') or current.get('frameSha256')!=t.get('frameSha256'):continue
        reg_path=base/f'{name}-registration.json'
        try:
            if sha(reg_path)!=t['registrationSha256']:continue
            ref=base/'reference-display-transform.json'
            if sha(ref)!=t['referenceDisplayTransformSha256']:continue
            qpaths=[p for p in (base/'correspondence-quality'/f'source-{name}').glob('promoted-*.json') if sha(p)==t['registrationQualitySha256']]
            if len(qpaths)!=1:continue
            q=read(qpaths[0]);quality=q['quality']
            if q['publishedRegistration']['sha256']!=t['registrationSha256'] or q['publishedRegistration']['generation']!=t['registrationGeneration'] or quality['landmarkIndexSha256']!=t['sourceLandmarkIndexSha256'] or quality['mapTransformSha256']!=t['referenceDisplayTransformSha256']:continue
        except (OSError,ValueError,KeyError,TypeError):continue
        if representation=='ros2':
            try:ros.append(ros2_evidence(t,q,authority_sha))
            except (ValueError,KeyError,TypeError):pass
        found=[]
        for p in (base/'standard-pose-factors').glob('*/receipt.json'):
            try:
                r=read(p);source_path=p.parent/'source-factors.json'
                if r['kind']!='native-fixed-reference-registration-candidate' or r['isAuthoritative'] is not False or r['mapModified'] is not False or r['metric'] is not False or r['heldoutNeverUsed'] is not True:continue
                if sha(source_path)!=r['sourceEvidenceSha256'] or p.parent.name!=r['sourceEvidenceSha256'] or r['landmarkIndexSha256']!=t['sourceLandmarkIndexSha256'] or r['referenceDisplayTransformSha256']!=t['referenceDisplayTransformSha256']:continue
                inp=read(source_path)
                for f in r['frames']:
                    if f['source']!=name or f['sourceRegistrationSha256']!=t['registrationSha256'] or f['sourceRegistrationQualitySha256']!=t['registrationQualitySha256'] or f['sourceRegistrationGeneration']!=t['registrationGeneration'] or f['sourceFrameSha256']!=q['frameSha256'] or f['lensEpoch']!=q['lensEpoch']:continue
                    raw=next(i for i in inp['frames'] if i['source']==name)
                    if raw['registrationSha256']!=f['sourceRegistrationSha256'] or raw['registrationQualitySha256']!=f['sourceRegistrationQualitySha256'] or raw['frameSha256']!=f['sourceFrameSha256'] or raw['trainingRows']!=f['trainingFactors'] or raw['heldoutRows']!=f['heldoutFactorsExcluded']:continue
                    found.append((p,r,f))
            except (OSError,ValueError,KeyError,TypeError,StopIteration):continue
        if not found:
            # Exact currently accepted registration, but no matching completed
            # native evidence. Do not present an older candidate as current.
            try:
                reg=read(reg_path);rows=quality['points']
                compatible=all(k in reg for k in ('f','k','stretch','cx','cy')) and quality['columns']==['landmarkId','u','v','heldOutByRule','usedInRefinement','outcome','dxFocalPx','dyFocalPx','bearingErrorDegrees']
                train=[z for z in rows if z[4]];held=[z for z in rows if z[3]]
                if compatible and train and held and all(not z[3] and z[6] is not None and z[7] is not None for z in train):
                    refresh.append({'source':name,'status':'new-registration-generation-awaiting-native-provider','registrationSha256':t['registrationSha256'],'registrationGeneration':t['registrationGeneration'],'registrationQualitySha256':t['registrationQualitySha256'],'registrationEvidenceFrameSha256':q['frameSha256'],'currentObservationFrameSha256':t['frameSha256'],'lensEpoch':q['lensEpoch'],'sourceLandmarkIndexSha256':t['sourceLandmarkIndexSha256'],'referenceDisplayTransformSha256':t['referenceDisplayTransformSha256'],'incumbentWorldFromCamera':t['worldFromCamera'],'trainingRows':len(train),'heldoutRows':len(held),'nativeCandidate':None,'note':'Existing accepted transform is unchanged. This exact registration has no current native factor result; no computation or dispatch is claimed.'})
            except (OSError,ValueError,TypeError,KeyError):pass
            continue
        # Content-addressed evidence: a repeat computed on the exact same
        # registration is the same source. Do not treat a candidate as a new pose.
        p,r,f=max(found,key=lambda x:x[0].stat().st_mtime_ns)
        results.append({'source':name,'status':'candidate-diagnostic-only','sourceRegistrationSha256':t['registrationSha256'],'sourceRegistrationGeneration':t['registrationGeneration'],'sourceRegistrationQualitySha256':t['registrationQualitySha256'],'registrationEvidenceFrameSha256':q['frameSha256'],'currentObservationFrameSha256':t['frameSha256'],'observationId':t.get('observationId'),'sourceLandmarkIndexSha256':t['sourceLandmarkIndexSha256'],'referenceDisplayTransformSha256':t['referenceDisplayTransformSha256'],'incumbentWorldFromCamera':t['worldFromCamera'],'incumbentDisplayFromCamera':t['displayFromCamera'],'nativeCandidateWorldFromCamera':f['candidateWorldFromCamera'],'provider':r['provider'],'receiptSha256':sha(p),'sourceEvidenceSha256':r['sourceEvidenceSha256'],'trainingFactors':f['trainingFactors'],'heldoutFactorsExcluded':f['heldoutFactorsExcluded'],'before':f['before'],'after':f['afterFinal'],'nativeUpdateSeconds':f['nativeUpdateSeconds'],'conditionalTrainingResidualCovariancePx2':f['conditionalTrainingResidualCovariancePx2'],'conditionalLinearizedPoseCovariance':f['conditionalLinearizedPoseCovariance'],'poseCovarianceConvention':'GTSAM Pose3 tangent, rotation xyz then translation xyz; conditional on fixed map and associations, not calibrated physical uncertainty.','sharedTrainingLandmarks':r['sharedTrainingLandmarks'],'betweenPoseFactors':r['betweenPoseFactors'],'metric':False,'captureTime':None,'isAuthoritative':False,'mapModified':False,'note':'Incumbent transform remains the accepted camera authority. Native candidate is evidence-only, no pose replacement or inferred inter-camera connection.'})
    return {'status':'ok' if results or ros else 'registration-graph-evidence-refresh-needed' if refresh else 'registration-graph-evidence-unavailable','kind':'native-current-registration-graph-diagnostic','sources':results,'refreshNeeded':refresh,**({'ros2Evidence':ros} if representation=='ros2' else {}),'isAuthoritative':False,'mapModified':False,'note':'Only exact current accepted calibration and source-matched native evidence. Refresh-needed entries contain no native candidate and do not imply dispatch. No physical covariance or unobserved relative pose constraints inferred.'}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',type=Path,required=True);a=p.parse_args();args=json.load(sys.stdin);print(json.dumps(query(a.state,args['authorizedSources'],args.get('source'),args.get('representation')),separators=(',',':'),allow_nan=False))

