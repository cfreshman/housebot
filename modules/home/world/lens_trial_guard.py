"""Per-source deliberate lens epoch gate; fixed SuperView localizer cannot promote alternates."""
import json,datetime as dt,re
from pathlib import Path

def read(path):
    try:return json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):return None

def lens_trial(root,source,for_relocalizer=False):
    root=Path(root);path=root/'camera-lens-trial.json';q=read(path) if path.exists() else None
    if path.exists() and q is None:return {'active':True,'trialId':'marker-unreadable'}
    if isinstance(q,dict) and q.get('schema')==1 and q.get('source')==source:
        if q.get('phase') not in ('restored','restoring') or q.get('restoreVerified') is not True or q.get('restoredLensMode')!='SuperView':return {'active':True,'trialId':q.get('trialId')}
    ep=root/f'camera-lens-epoch-{source}.json';e=read(ep) if ep.exists() else None
    if ep.exists() and (not isinstance(e,dict) or e.get('schema')!=1 or e.get('source')!=source or e.get('phase')!='settled'):
        return {'active':True,'trialId':(e or {}).get('epoch','lens-epoch-unsettled')}
    if e:
        req,rep=e.get('requestedMode'),e.get('readbackMode');epoch=e.get('epoch');reg=read(root/'calibration'/f'{source}-registration.json') or {};l=reg.get('lensCalibration') or {};model=reg.get('lensModel') or {}
        if req!=3 or rep!=3:
            # Fixed SuperView PnP is never permitted to solve alternate optics.
            if for_relocalizer:return {'active':True,'trialId':epoch}
            if not (l.get('validated') is True and l.get('epoch')==epoch and l.get('requestedMode')==req and l.get('reportedMode')==rep and model.get('validated') is True):return {'active':True,'trialId':epoch}
        elif l and (l.get('requestedMode')!=3 or l.get('reportedMode')!=3):
            if not for_relocalizer:return {'active':True,'trialId':epoch}
    if q and q.get('source')==source and q.get('phase')=='restoring':return {'active':False,'trialId':q.get('trialId'),'restoring':True}
    return None

def timestamp(s):
 try:return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
 except (TypeError,ValueError,AttributeError):return None

def commanding_pose_window(root,source,cam,guard,pose_at,now):
 # This is a timestamp-limited evidence exception, NOT current-world camera validity.
 # Physical optical command may already be in flight; only an independently verified old frame and
 # the same accepted previous generation authorize source-local pose geometry.
 e=read(Path(root)/f'camera-lens-epoch-{source}.json') or {}
 if e.get('schema')!=1 or e.get('source')!=source or e.get('phase')!='commanding':return None
 if guard.get('validForWorldGeometry') is not True or guard.get('motionStatus')!='stable':return None
 generation=cam.get('registeredAt')
 if generation is None or e.get('previousRegistrationGeneration')!=generation or any(guard.get(k)!=generation for k in ('registrationGeneration','markerGeneration','poseGeneration')):return None
 previous=e.get('previousRequestedMode');reported=e.get('previousReportedMode');lens=cam.get('lensCalibration') or {}
 if previous==reported==3:
  if cam.get('lensModel') or (lens and (lens.get('requestedMode')!=3 or lens.get('epoch')!=e.get('previousEpoch'))):return None
 elif not(lens.get('validated') is True and lens.get('epoch')==e.get('previousEpoch') and lens.get('requestedMode')==previous and lens.get('reportedMode')==reported and (cam.get('lensModel') or {}).get('validated') is True):return None
 sha=e.get('lastVerifiedOldFrameSha');start=timestamp(e.get('startedAt'));last=timestamp(e.get('lastVerifiedOldFrameAt'));pose=timestamp(pose_at)
 if not isinstance(sha,str) or not re.fullmatch('[a-f0-9]{64}',sha) or any(x is None for x in (start,last,pose)):return None
 clock=now.timestamp() if hasattr(now,'timestamp') else float(now)
 if not (start-.5<=pose<=last<=clock+.1 and -.1<=clock-pose<=.75 and -.1<=clock-last<=.75):return None
 return {'validForPoseGeometry':True,'validForPoseGeometryThrough':e['lastVerifiedOldFrameAt'],'poseGeometryObservedAt':pose_at,'poseGeometryRegistrationGeneration':generation,'poseGeometryPreviousEpoch':e.get('previousEpoch'),'poseGeometryVerifiedOldFrameSha':sha,'poseGeometryReason':'exact prior optical generation with fresh independently verified old-pixel timestamp ceiling'}
