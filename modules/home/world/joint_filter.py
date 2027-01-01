"""Per-joint time-aware Kalman and learned bone constraints, preserving measurement provenance."""
import math,datetime as dt
from collections import deque
import numpy as np
EDGES=(('left_0','right_0'),('left_leg_0','right_leg_0'),('left_0','left_leg_0'),('right_0','right_leg_0'),('left_0','left_1'),('left_1','left_2'),('right_0','right_1'),('right_1','right_2'),('left_leg_0','left_leg_1'),('left_leg_1','left_leg_2'),('left_leg_2','left_leg_3'),('right_leg_0','right_leg_1'),('right_leg_1','right_leg_2'),('right_leg_2','right_leg_3'))
DERIVED={'pelvis','neck','spine'}
I3=np.eye(3);H=np.c_[I3,np.zeros((3,3))]
def iso(x):return dt.datetime.fromtimestamp(x,dt.timezone.utc).isoformat()
def time_of(s):return dt.datetime.fromisoformat(s).timestamp()
def clean_cov(v,fallback):
 try:
  q=np.array(v,float);assert q.shape==(3,3) and np.isfinite(q).all();e,u=np.linalg.eigh((q+q.T)*.5);return (u*np.clip(e,.0009,1.6))@u.T
 except (ValueError,TypeError,AssertionError,np.linalg.LinAlgError):return I3*fallback*fallback

def clip_correction(p,ref,R,limit=2.5,absolute=.22):
 delta=p-ref;norm=float(np.linalg.norm(delta));dist=float(delta@np.linalg.solve(R,delta));factor=min(1.,limit/math.sqrt(max(dist,1e-12)),absolute/max(norm,1e-12));return ref+delta*factor

class JointFilter:
 def __init__(self):self.states={};self.bones={e:deque(maxlen=50) for e in EDGES};self.latest=None;self.raw=None;self.rejected=0;self.resets=0;self.registration={}
 def predict(self,t,when,name):
  elapsed=max(0.,min(1.,when-t['stamp']));F=np.block([[I3,elapsed*I3],[np.zeros((3,3)),I3]]);G=np.vstack([.5*elapsed**2*I3,elapsed*I3]);distal=name.endswith('_2') or name.endswith('_3') or name.endswith('_1');accel=16. if distal else 10.;Q=G@G.T*accel**2+np.eye(6)*1e-6;return F@t['x'],F@t['P']@F.T+Q
 def create(self,z,R,when):return {'x':np.r_[z,np.zeros(3)],'P':np.block([[R,np.zeros((3,3))],[np.zeros((3,3)),I3*2.5**2]]),'stamp':when,'lastRaw':z,'lastRawAt':when,'hits':1,'lastDisplay':z.copy()}
 def noise(self,raw,key,stereo):
  q=(raw.get('jointEvidence') or {}).get(key,{})
  return clean_cov(q.get('covarianceXYZ'),.16 if stereo else .45)
 def bone_targets(self):
  targets={}
  for e,arr in self.bones.items():
   if len(arr)<8:continue
   med=float(np.median(arr));mad=float(np.median(np.abs(np.array(arr)-med)));targets[e]=(med,max(.025,1.4826*mad),len(arr))
  return targets
 def learn(self,raw,joints):
  if 'two-view' not in raw.get('space','') or raw.get('arrivalSkewMs',200)>120:return
  ev=raw.get('jointEvidence') or {}
  for a,b in EDGES:
   if a not in joints or b not in joints:continue
   ea,eb=ev.get(a,{}),ev.get(b,{})
   if min(ea.get('minimumConfidence',0),eb.get('minimumConfidence',0))<.65 or max(ea.get('maxReprojectionPx',100),eb.get('maxReprojectionPx',100))>12:continue
   length=float(np.linalg.norm(joints[b]-joints[a]));arr=self.bones[(a,b)]
   if not .045<length<1.7:continue
   if len(arr)>=8:
    med=float(np.median(arr));mad=float(np.median(np.abs(np.array(arr)-med)))
    if abs(length-med)>max(.33*med,4.0*mad,.08):continue
   arr.append(length)
 def update(self,raw):
  if not raw or not raw.get('space','').startswith('room-absolute,') or not raw.get('joints'):self.latest=None;return None
  registration=raw.get('sourceRegistration') or {}
  if any(k in self.registration and self.registration[k]!=v for k,v in registration.items()):self.states.clear();self.bones={e:deque(maxlen=50) for e in EDGES}
  self.registration.update(registration)
  when=time_of(raw['observedAt']);stereo='two-view' in raw['space'];measure={k:np.array(v,float) for k,v in raw['joints'].items() if k not in DERIVED and len(v)==3 and np.isfinite(v).all()};observed={};Rmap={};covs={};statuses={};self.rejected=0;self.resets=0
  for k,z in measure.items():
   R=self.noise(raw,k,stereo);Rmap[k]=R;t=self.states.get(k)
   if t is None or when-t['stamp']>.75:
    t=self.create(z,R,when);self.states[k]=t;observed[k]=z.copy();covs[k]=R;statuses[k]='observed-filtered';continue
   if when<t['stamp']-.03:continue
   elapsed=max(.015,when-t['stamp']);x,P=self.predict(t,when,k);S=H@P@H.T+R;delta=z-H@x;mahal=float(delta@np.linalg.solve(S,delta));rawdist=float(np.linalg.norm(z-t['lastRaw']));limit=(14. if k.endswith('_2') or k.endswith('_3') else 9.)*elapsed+.15+2*math.sqrt(float(np.linalg.eigvalsh(R).max()))
   if rawdist>limit:
    statuses[k]='rejected-measurement';self.rejected+=1;continue
   if mahal>16.3:
    if not stereo:statuses[k]='rejected-measurement';self.rejected+=1;continue
    # A new well-supported stereo measurement may change a motion estimate rapidly. 
    # Reinitialize, do not force a genuine observed joint onto a stale prediction.
    t=self.create(z,R,when);self.states[k]=t;observed[k]=z.copy();covs[k]=R;statuses[k]='observed-reset';self.resets+=1;continue
   K=np.linalg.solve(S,H@P).T;post=x+K@delta;I=np.eye(6)-K@H;Ppost=I@P@I.T+K@R@K.T;t.update(x=post,P=Ppost,stamp=when,lastRaw=z,lastRawAt=when,hits=t['hits']+1)
   # Position displayed is a bounded measurement posterior, not a future extrapolation.
   observed[k]=clip_correction(post[:3],z,R,2.0,.20 if stereo else .45);covs[k]=Ppost[:3,:3];statuses[k]='observed-filtered'
  self.learn(raw,{k:measure[k] for k in observed});targets=self.bone_targets();applied=0
  # Weighted constrained smoothing only across pairs actually observed/accepted in this frame.
  for _ in range(2):
   for (a,b),(length,spread,count) in targets.items():
    if a not in observed or b not in observed:continue
    v=observed[b]-observed[a];distance=np.linalg.norm(v)
    if distance<.015:continue
    difference=distance-length
    if abs(difference)<max(.035,spread):continue
    axis=v/distance;wa=max(.0009,float(axis@covs[a]@axis));wb=max(.0009,float(axis@covs[b]@axis));correction=axis*float(np.clip(difference,-.12,.12))*.65
    observed[a]=clip_correction(observed[a]+correction*wa/(wa+wb),measure[a],Rmap[a],2.0,.22 if stereo else .45);observed[b]=clip_correction(observed[b]-correction*wb/(wa+wb),measure[b],Rmap[b],2.0,.22 if stereo else .45);applied+=1
  for k,v in observed.items():self.states[k]['lastDisplay']=v.copy()
  # Derive trunk centers from accepted shoulders/hips; never synthesize a missing extremity.
  display=dict(observed);joint_states=dict(statuses)
  if 'left_0' in observed and 'right_0' in observed:display['neck']=(observed['left_0']+observed['right_0'])*.5;joint_states['neck']='derived-observed'
  if 'left_leg_0' in observed and 'right_leg_0' in observed:display['pelvis']=(observed['left_leg_0']+observed['right_leg_0'])*.5;joint_states['pelvis']='derived-observed'
  if 'neck' in display and 'pelvis' in display:display['spine']=(display['neck']+display['pelvis'])*.5;joint_states['spine']='derived-observed'
  # Last-observed joints may remain visible briefly only if a learned bone connects to
  # a currently accepted parent and the previously displayed coordinate remains plausible.
  for a,b in EDGES:
   if a not in observed or b in display or b in measure or (a,b) not in targets:continue
   t=self.states.get(b)
   if not t or t['hits']<5 or not 0<=when-t['lastRawAt']<=.25:continue
   length,spread,_=targets[(a,b)];old=t['lastDisplay']
   if abs(np.linalg.norm(old-observed[a])-length)<=max(.11,2.5*spread):display[b]=old.copy();joint_states[b]='held-last-observed'
  self.latest={'filteredJoints':{k:v.tolist() for k,v in observed.items()},'displayJoints':{k:v.tolist() for k,v in display.items()},'jointStates':joint_states,'filteredAt':raw['observedAt'],'learnedBoneCount':len(targets),'kinematicCorrections':applied,'rejectedJointMeasurements':self.rejected,'resetJointMeasurements':self.resets,'filterMethod':'per-joint constant-velocity Kalman, camera-ray covariance and robust observed stereo bone lengths; measurement-bounded display'};self.raw=raw
  return self.latest
 def beliefs(self,now):
  result={}
  for k,t in list(self.states.items()):
   age=max(0,now-t['lastRawAt'])
   if age>1.0:self.states.pop(k);continue
   x,P=self.predict(t,now,k);observed=self.latest and k in self.latest['filteredJoints'] and age<=.28;result[k]={'state':'filtered-observed' if observed else 'predicted','position':x[:3].tolist(),'covarianceXYZ':P[:3,:3].tolist(),'observedAt':iso(t['lastRawAt']),'evidenceAgeMs':round(age*1000,1)}
  return result
