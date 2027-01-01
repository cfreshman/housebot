"""Current operational registration eligibility: authority = floor tracker published guard.
Read-only; never infer world validity from background motion or an old calibration alone.
"""
import datetime as dt,json
from pathlib import Path
def read(p):
 try:return json.loads(Path(p).read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return {}
def stamp(v):
 try:return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
 except (TypeError,ValueError,AttributeError):return None
def current_validity(root,source,now,reg=None,guarddoc=None,scene=None):
 root=Path(root);reg=read(root/'calibration'/f'{source}-registration.json') if reg is None else reg
 doc=read(root/'camera-registration-validity.json') if guarddoc is None else guarddoc
 g=doc.get('sources',{}).get(source,{})
 e=read(root/f'camera-lens-epoch-{source}.json')
 gen=reg.get('registeredAt');t=stamp(doc.get('updatedAt'));fresh=t is not None and -.5<=now-t<=2;reason=g.get('reason','no current authoritative geometry decision')
 generations=('registrationGeneration','markerGeneration') if g.get('cameraOnlyAuthority') is True else ('registrationGeneration','markerGeneration','poseGeneration')
 valid=fresh and g.get('validForWorldGeometry') is True and gen is not None and all(g.get(k)==gen for k in generations)
 if not fresh:reason='geometry validity receipt stale or unavailable'
 elif gen is None or any(g.get(k)!=gen for k in generations):reason='registration generation not acknowledged'
 l=reg.get('lensCalibration') or {}
 if e and (e.get('phase')!='settled' or e.get('source')!=source):valid=False;reason='lens transition or unsettled optical epoch'
 elif e and (e.get('requestedMode')!=3 or e.get('readbackMode')!=3):
  if not(l.get('validated') is True and l.get('epoch')==e.get('epoch') and l.get('requestedMode')==e.get('requestedMode') and l.get('reportedMode')==e.get('readbackMode') and (reg.get('lensModel') or {}).get('validated') is True):valid=False;reason='exact alternate optical registration unacknowledged'
 elif e and l and (l.get('requestedMode')!=3 or l.get('reportedMode')!=3):valid=False;reason='restored broad optical registration unacknowledged'
 if scene is not None:
  cam=next((c for c in scene.get('cameras',[]) if c.get('id')==source),{})
  if cam.get('motion',{}).get('registrationGeneration')!=gen or cam.get('motion',{}).get('registrationValidity',{}).get('validForWorldGeometry') is not True:valid=False;reason='room camera geometry has not acknowledged exact generation'
 return {'schema':1,'source':source,'validForWorldGeometry':bool(valid),'validForPoseGeometry':bool(valid and (g.get('validForPoseGeometry') is True if g.get('cameraOnlyAuthority') else g.get('poseGeneration')==gen)),'registrationGeneration':gen,'guardedAt':g.get('guardedAt'),'authorityUpdatedAt':doc.get('updatedAt'),'authorityAgeMs':round((now-t)*1000,2) if t is not None else None,'reason':reason,'motionStatus':g.get('motionStatus','unknown'),'relocalizeRequested':bool(g.get('relocalizeRequested')),'lensEpoch':e.get('epoch'),'lensPhase':e.get('phase'),'requestedMode':e.get('requestedMode'),'reportedMode':e.get('readbackMode')}

def independent_camera_guard(source,reg,registration_sha,authority,pose_motion,pose_observed_at,now):
 """Camera-only authority uses the independent producer's fresh two-frame result.
 Pose geometry independently requires an actual fresh matching generation."""
 a=authority.get('sources',{}).get(source,{})
 fresh=stamp(authority.get('updatedAt'));at=stamp(a.get('observedAt'));gen=reg.get('registeredAt')
 lens=(reg.get('lensCalibration') or {}).get('epoch');status=a.get('alignment',{}).get('status','unknown')
 current=bool(gen and registration_sha and lens and fresh is not None and at is not None and -.5<=now.timestamp()-fresh<=2.5 and -.5<=now.timestamp()-at<=2.5 and a.get('source')==source and a.get('registrationGeneration')==gen and a.get('registrationSha256')==registration_sha and a.get('lensEpoch')==lens and a.get('state')=='registered' and a.get('validCameraGeometry') is True and status=='stable' and not a.get('relocalizeRequested'))
 posegen=(pose_motion or {}).get('registrationGeneration');pose_at=stamp(pose_observed_at)
 pose_current=bool(current and posegen==gen and pose_at is not None and -.15<=now.timestamp()-pose_at<1)
 guard={'source':source,'registrationGeneration':gen,'markerGeneration':a.get('registrationGeneration'),'poseGeneration':posegen,'markerObservedAt':a.get('observedAt'),'markerAgeSeconds':round(now.timestamp()-at,3) if at is not None else None,'motionStatus':status,'validForWorldGeometry':current,'validForPoseGeometry':pose_current,'cameraOnlyAuthority':True,'relocalizeRequested':bool(a.get('relocalizeRequested')),'reason':a.get('reason','independent camera authority unavailable'),'guardedAt':now.isoformat()}
 if not current and a.get('validCameraGeometry') is True:guard['reason']='independent camera registration evidence stale or generation/optical identity mismatched'
 motion={'registrationGeneration':gen,'observedAt':a.get('observedAt'),'status':status,'needsRelocalization':guard['relocalizeRequested']}
 return guard,motion