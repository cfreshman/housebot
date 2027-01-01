"""Independent image-motion evidence. Never claims world depth or velocity."""
import numpy as np,math,collections,datetime as dt
def sample(info,sensor_alias):
 pose=info.get('pose') or []
 if len(pose)<25 or not info.get('registrationMatched') or not info.get('registrationGeneration'):return None
 indices=(11,12,23,24);q=np.array([[pose[i]['x']*1920,pose[i]['y']*1080] for i in indices]);confidence=min(min(pose[i].get('visibility')or 0,pose[i].get('presence')or 0) for i in indices)
 if confidence<.65 or not np.isfinite(q).all() or (q[:,0]<0).any() or (q[:,0]>1920).any() or (q[:,1]<0).any() or (q[:,1]>1080).any():return None
 torso=np.linalg.norm(q[:2].mean(0)-q[2:].mean(0))
 if torso<12:return None
 return {'sourceObservationId':info['observationId'],'time':dt.datetime.fromisoformat(info['observedAt']).timestamp(),'center':q.mean(0),'torsoPixels':float(torso),'minimumConfidence':float(confidence),'registrationGeneration':info['registrationGeneration'],'sensorAlias':sensor_alias}
class SourceMotionEvidence:
 def __init__(self):self.history={}
 def add(self,source,info,alias):
  x=sample(info,alias)
  if not x:return
  q=self.history.setdefault(source,collections.deque(maxlen=40))
  if q and (q[-1]['registrationGeneration']!=x['registrationGeneration'] or q[-1]['sensorAlias']!=x['sensorAlias'] or x['time']-q[-1]['time']>1.0):q.clear()
  if q and (x['sourceObservationId']==q[-1]['sourceObservationId'] or x['time']<=q[-1]['time']):return
  q.append(x)
 def remove(self,sources):
  for s in sources:self.history.pop(s,None)
 def summary(self,now):
  out={}
  for source,q in self.history.items():
   v=[x for x in q if -.05<=now-x['time']<=1.8]
   if len(v)<7 or v[-1]['time']-v[0]['time']<.8:continue
   t=np.array([x['time'] for x in v]);span=t[-1]-t[0];a=[x for x in v if x['time']<=t[0]+span*.30];b=[x for x in v if x['time']>=t[-1]-span*.30]
   if min(len(a),len(b))<2:continue
   C=np.array([x['center'] for x in v]);L=np.array([x['torsoPixels'] for x in v]);A=np.median([x['center'] for x in a],axis=0);B=np.median([x['center'] for x in b],axis=0);T=float(np.median([x['time'] for x in b])-np.median([x['time'] for x in a]));scale=float(np.median(L));motion=float(np.linalg.norm(B-A)/scale/max(T,.05));growth=float(abs(np.log(np.median([x['torsoPixels'] for x in b])/np.median([x['torsoPixels'] for x in a])))/max(T,.05))
   jitter=max(float(np.median(np.linalg.norm(np.array([x['center'] for x in a])-A,axis=1))),float(np.median(np.linalg.norm(np.array([x['center'] for x in b])-B,axis=1))))/scale
   out[source]={'sourceObservationIds':[v[0]['sourceObservationId'],v[-1]['sourceObservationId']],'registrationGeneration':v[-1]['registrationGeneration'],'frameCount':len(v),'spanSeconds':span,'imageNetMotionTorsoLengthsPerSecond':motion,'apparentTorsoLogScaleChangePerSecond':growth,'endpointJitterTorsoLengths':jitter,'minimumConfidence':min(x['minimumConfidence'] for x in v),'note':'source-local independent observed image motion; depth ambiguity and articulation remain, not world speed'}
  return out
