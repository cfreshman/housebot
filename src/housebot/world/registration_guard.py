"""Registration validity from independently observed background alignment, not person motion."""
import datetime as dt
class RegistrationGuard:
 def __init__(self):self.states={}
 def evaluate(self,source,registration,motion,pose_motion,now):
  gen=registration.get('registeredAt') if registration else None;marker_gen=motion.get('registrationGeneration');raw_gen=pose_motion.get('registrationGeneration') if pose_motion else None;mark=motion.get('observedAt');status=motion.get('status','unknown')
  try:age=(now-dt.datetime.fromisoformat(mark)).total_seconds()
  except (TypeError,ValueError):age=999.
  old=self.states.get(source);changed=not old or old['generation']!=gen
  if changed:old={'generation':gen,'lastMarker':None,'unverified':0,'stable':0,'latched':False,'reason':'awaiting registration acknowledgement'}
  fresh=marker_gen==gen and gen is not None and -.25<=age<=2.8
  # Count only distinct current marker observations; a 10Hz consumer cannot count one stale marker repeatedly.
  if fresh and mark!=old['lastMarker']:
   old['lastMarker']=mark
   if status=='stable' and not motion.get('needsRelocalization'):
    old['stable']+=1;old['unverified']=0
    if old['stable']>=2 or changed:old['latched']=False;old['reason']='stable reference alignment'
   else:
    old['stable']=0;old['unverified']+=1
    if motion.get('needsRelocalization') or status=='moved':old['latched']=True;old['reason']='background movement detected'
    elif old['unverified']>=2:old['latched']=True;old['reason']='reference alignment unverified across distinct observations'
  # A producer-latched move cannot be cleared by cached alignment; only new accepted registration can replace it.
  if fresh and motion.get('needsRelocalization'):old['latched']=True;old['reason']='background movement detected'
  if gen is None:reason='no registration';valid=False;request=False
  elif not fresh:reason='camera registration acknowledgement pending or stale background evidence';valid=False;request=False
  elif old['latched']:reason=old['reason'];valid=False;request=True
  elif raw_gen!=gen:reason='pose registration generation acknowledgement pending';valid=False;request=False
  elif old['reason']=='awaiting registration acknowledgement' and status!='stable':reason='initial reference alignment unverified';valid=False;request=old['unverified']>=2
  else:reason='stable reference alignment' if status=='stable' else 'brief uncertain reference; previous valid registration';valid=True;request=False
  result={'source':source,'registrationGeneration':gen,'markerGeneration':marker_gen,'poseGeneration':raw_gen,'markerObservedAt':mark,'markerAgeSeconds':round(age,3),'motionStatus':status,'validForWorldGeometry':valid,'relocalizeRequested':request,'reason':reason,'distinctUnverified':old['unverified'],'stableObservations':old['stable'],'guardedAt':now.isoformat()}
  self.states[source]=old;return result
