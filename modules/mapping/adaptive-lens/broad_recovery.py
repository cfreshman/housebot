"""Strict current broad anchor acknowledgement. Never substitutes sensor proof."""
import datetime as dt, math
def stamp(s):
 try:return dt.datetime.fromisoformat(s).timestamp()
 except (ValueError,TypeError,AttributeError):return None
def eligible_recovery(epoch,reg,cache):
 return (epoch.get('phase')=='settled' and epoch.get('requestedMode')==epoch.get('readbackMode')==3 and bool(epoch.get('epoch'))
         and cache.get('source')==epoch.get('source') and bool(cache.get('mountRevision')) and cache.get('entries',{}).get('3',{}).get('validated') is True
         and (reg.get('lensCalibration') or {}).get('epoch')!=epoch.get('epoch'))
def exact_ack(epoch,reg,guard,cache):
 lens=reg.get('lensCalibration') or {}; proof=lens.get('activationEvidence') or {}; q=proof.get('opticalProof') or {}
 gen=stamp(reg.get('registeredAt')); first=stamp(epoch.get('firstFreshFrameAt')); frame=stamp(proof.get('frameObservedAt'))
 try:
  quality=(q['verified']>=35 and q['verified']>=.6*q['matches'] and q['cells']>=5 and q['medianNativePx']<=4 and q['p90NativePx']<=8 and abs(q['scale']/q['expectedScale']-1)<.07)
 except (KeyError,TypeError,ZeroDivisionError):quality=False
 return bool(epoch.get('phase')=='settled' and epoch.get('requestedMode')==epoch.get('readbackMode')==3 and bool(epoch.get('epoch'))
  and lens.get('validated') is True and lens.get('epoch')==epoch.get('epoch') and lens.get('requestedMode')==lens.get('reportedMode')==3
  and lens.get('mountRevision')==cache.get('mountRevision') and bool(cache.get('mountRevision'))
  and cache.get('source')==epoch.get('source')==proof.get('source') and cache.get('entries',{}).get('3',{}).get('validated') is True
  and proof.get('epoch')==epoch.get('epoch') and proof.get('requestedMode')==proof.get('reportedMode')==3
  and isinstance(proof.get('frameSha256'),str) and len(proof['frameSha256'])==64 and quality
  and first is not None and gen is not None and frame is not None and gen>=frame>=first
  and guard.get('validForWorldGeometry') is True and guard.get('motionStatus')=='stable'
  and all(stamp(guard.get(k))==gen for k in ('registrationGeneration','markerGeneration','poseGeneration')))
def complete(cache):
 return all(cache.get('entries',{}).get(m,{}).get('validated') is True for m in ('3','0','4','2'))
