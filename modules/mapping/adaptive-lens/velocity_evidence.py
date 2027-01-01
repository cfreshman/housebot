"""Grounded velocity corroboration from existing independent source receipt intervals."""
import math,numpy as np

def resolve_velocity(belief,guards):
 raw=np.asarray(belief.get('velocityXZ'),float)
 if raw.shape!=(2,) or not np.isfinite(raw).all():return raw.tolist(),{}
 current_ids=set(belief.get('sourceObservationIds') or []);records={}
 for source,e in (belief.get('imageMotionEvidence') or {}).items():
  g=guards.get(source,{}) or {};ids=e.get('sourceObservationIds') or []
  if not g.get('validForWorldGeometry') or g.get('registrationGeneration')!=e.get('registrationGeneration') or len(ids)!=2 or ids[-1] not in current_ids:continue
  try:
   m,growth,jitter,span,conf=[float(e[k]) for k in ('imageNetMotionTorsoLengthsPerSecond','apparentTorsoLogScaleChangePerSecond','endpointJitterTorsoLengths','spanSeconds','minimumConfidence')]
   if not all(math.isfinite(x) and x>=0 for x in (m,growth,jitter,span,conf)) or span<.8 or e.get('frameCount',0)<7 or conf<.65:continue
  except (KeyError,TypeError,ValueError):continue
  # Dimensionless, measured torso motion and apparent-scale rate; near-noise bounds
  # cover actual stationary p90 (~.11-.13) and are below actual moving medians (~.48-.64).
  quiet=m<=.16 and growth<=.075 and jitter<=.08
  moving=m>=max(.25,3*jitter/max(span,.1)) or growth>=.12
  records[source]={'state':'moving' if moving else 'quiet' if quiet else 'ambiguous','imageMotion':m,'scaleChange':growth,'jitter':jitter,'receipts':ids,'registrationGeneration':e['registrationGeneration']}
 M=belief.get('velocityMahalanobisSquared');M=float(M) if isinstance(M,(int,float)) and math.isfinite(M) else None
 quiet=bool(records) and all(v['state']=='quiet' for v in records.values());moving=any(v['state']=='moving' for v in records.values());velocity=raw.copy();reason='world-velocity-preserved';hint=None
 # 95% 2D chi-square standard: unsupported velocity must NOT be extrapolated
 # at full magnitude when independent actual image series also corroborates quiet.
 # A single view cannot prove zero depth travel; retain stronger facing onset margin.
 if quiet and M is not None and M<5.991 and not moving:
  # Lower bound on directional speed is zero inside the velocity uncertainty ellipse;
  # retain an attenuated trend rather than invent certainty. Existing position covariance
  # remains untouched, and the envelope retains local and facing-onset displacement.
  weight=min(1.,math.sqrt(max(0.,M)/5.991));weight=max(.10 if len(records)>=2 else .25,weight*weight)
  velocity=raw*weight;reason='quiet-image-and-statistically-unsupported-world-velocity';hint={'quietSources':len(records),'quiet':True}
 elif moving:
  reason='independent-image-motion-corroborates-travel'
  if M is not None and M<5.991:
   # Observed motion verifies movement, not noisy monocular depth speed. Retain
   # direction; shrink statistically unsupported magnitude toward expected mean.
   weight=.5+.5*math.sqrt(max(0.,M)/5.991);velocity=raw*weight;reason='image-motion-confirmed-world-speed-uncertain'
 elif quiet:reason='quiet-image-but-world-velocity-significant-or-unknown'
 elif M is not None and M<5.991:
  # No independent image interval is not evidence of stillness, but a weak
  # Kalman velocity is also not a confident travel prediction. Use a soft
  # uncertainty-conditioned population-zero prior for expected movement only;
  # original velocity/covariance remain published and positions unchanged.
  weight=max(.25,math.sqrt(max(0.,M)/5.991));velocity=raw*weight;reason='world-velocity-statistically-weak-image-interval-unavailable'
 return velocity.tolist(),{'rawVelocityXZ':raw.tolist(),'usedVelocityXZ':velocity.tolist(),'velocityMahalanobisSquared':M,'independentImageMotion':records,'velocityBasis':reason,'motionHint':hint}

if __name__=='__main__':
 base={'velocityXZ':[0,2.0],'velocityMahalanobisSquared':.4,'sourceObservationIds':[12,15]}; guards={'a':{'validForWorldGeometry':True,'registrationGeneration':'g'},'b':{'validForWorldGeometry':True,'registrationGeneration':'h'}}
 def ev(i,g,m=.06,scale=.02):return {'sourceObservationIds':[i-5,i],'registrationGeneration':g,'frameCount':8,'spanSeconds':1.6,'minimumConfidence':.98,'imageNetMotionTorsoLengthsPerSecond':m,'apparentTorsoLogScaleChangePerSecond':scale,'endpointJitterTorsoLengths':.02}
 v,e=resolve_velocity({**base,'imageMotionEvidence':{'a':ev(12,'g'),'b':ev(15,'h')}},guards);assert abs(v[1]-.2)<1e-8 and e['motionHint']['quietSources']==2
 v,e=resolve_velocity({**base,'imageMotionEvidence':{'a':ev(12,'g')}},guards);assert abs(v[1]-.5)<1e-8
 for change in [{'a':ev(12,'g',.5,.18)},{'a':ev(12,'g'), 'b':ev(15,'h',.6,.16)},{'a':ev(12,'wrong')},{'a':ev(11,'g')},{}]:
  v,e=resolve_velocity({**base,'imageMotionEvidence':change},guards);assert 0<v[1]<=2 and e.get('motionHint') is None
 v,e=resolve_velocity({**base,'velocityMahalanobisSquared':8,'imageMotionEvidence':{'a':ev(12,'g')}},guards);assert v==[0.,2.]
 print('8 receipt-bound quiet/motion/significant-world/invalid-generation/invalid-ID/unknown fixtures PASS')


