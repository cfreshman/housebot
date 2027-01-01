"""Anonymous shared-world body continuity for optical framing only.
Held evidence is not a new detection or an occupancy update. Its expected physical
position and uncertainty evolve from the last actual accepted world body.
"""
import math,time,datetime as dt,numpy as np

def ts(s):
 try:return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
 except (AttributeError,ValueError,TypeError):return 0.
class BodyMemory:
 def __init__(self):self.expected=None;self.items={}
 def update(self,expected,candidates,actualIds):
  if expected!=self.expected:self.items={};self.expected=expected
  if not expected:return
  actual={k:v for k,v in candidates.items() if k in actualIds and ts(v.get('observedAt'))>0}
  if len(actual)==expected:
   # Complete fresh anonymous evidence supersedes aliases; never inflate count.
   self.items=dict(actual);return
  for k,v in actual.items():
   if k in self.items and ts(v['observedAt'])>=ts(self.items[k]['observedAt']):self.items[k]=v
   elif len(self.items)==expected:
    # A single nearest physically continuous old body may get a fresh world ID.
    near=[(float(np.linalg.norm(np.asarray(old['root'])-np.asarray(v['root']))),key) for key,old in self.items.items() if key not in actualIds]
    near.sort()
    if near and near[0][0]<=.35*float(v['bodyScale']) and (len(near)==1 or near[1][0]-near[0][0]>.15*float(v['bodyScale'])):
     old=near[0][1];self.items.pop(old);self.items[k]=v
 def missing(self,expected,actualIds):
  if not expected or expected!=self.expected or len(self.items)!=expected:return []
  return [(k,v) for k,v in self.items.items() if k not in actualIds]

def propagate(v,now=None):
 now=time.time() if now is None else now;age=max(0.,now-ts(v['observedAt']));root=np.asarray(v['root'],float);normal=np.asarray(v['normal'],float);normal/=np.linalg.norm(normal);velocity=np.asarray(v['velocity'],float);scale=float(v['bodyScale']);rate=float(np.linalg.norm(velocity)/scale)
 # Do not extrapolate a weak near-zero monocular velocity indefinitely. With no
 # new motion evidence, its expected displacement converges to the last observed
 # position plus a short evidence-window trend. Actual corroborated travel keeps
 # its direction and magnitude, and expanding uncertainty stays separate.
 basis=v.get('velocityBasis','');weakWorld=basis in ('world-velocity-statistically-weak-image-interval-unavailable','quiet-image-and-statistically-unsupported-world-velocity');corroborated=basis in ('independent-image-motion-corroborates-travel','image-motion-confirmed-world-speed-uncertain');credibleStationary=bool(v.get('quiet')) or (v.get('posture') in ('seated','reclining') and rate<.12) or (weakWorld and rate<.12) or (rate<.04 and not corroborated)
 tau=1.8 # actual independently observed source-motion interval, not an exit timer
 elapsed= tau*(-math.expm1(-age/tau)) if credibleStationary else age
 effective=velocity*math.exp(-age/tau) if credibleStationary else velocity
 dy=-(normal[0]*velocity[0]+normal[2]*velocity[1])/max(.3,normal[1]);delta=np.array([velocity[0],dy,velocity[1]])*elapsed;P=np.asarray(v['covarianceXZ'],float);Pv=np.asarray(v.get('velocityCovarianceXZ') or [[0.,0.],[0.,0.]],float);sigma=np.sqrt(np.maximum(np.diag(Pv),0)) if Pv.shape==(2,2) else np.zeros(2)
 # Conditional process uncertainty is body-relative and posture/movement dependent.
 # It grows with actual unobserved elapsed time and existing Kalman uncertainty,
 # not a timeout that asserts movement/departure. Stationary uncertainty expands
 # much slower than an observed moving body's plausible path.
 quiet=credibleStationary;weak=rate<.12
 process_fraction=.025 if quiet else .05 if weak else .12
 growth=np.minimum(np.maximum(sigma*.15,scale*.015),scale*process_fraction);Pnew=P+np.diag((growth*age)**2)
 return {'ageSeconds':age,'root':(root+delta).tolist(),'points':(np.asarray(v['points'],float)+delta).tolist(),'joints':{k:(np.asarray(p,float)+delta).tolist() for k,p in v['joints'].items()},'covarianceXZ':Pnew.tolist(),'uncertaintyGrowthPerSecond':growth.tolist(),'velocity':effective.tolist(),'lastObservedVelocity':velocity.tolist(),'credibleStationary':credibleStationary,'bodyScale':scale,'posture':v.get('posture'),'height':v.get('height'),'observedAt':v['observedAt'],'sourceObservationIds':v.get('sourceObservationIds',[]),'supportingSources':v.get('supportingSources',[]),'motionHint':{'quiet':True,'quietSources':int(v.get('quietSources',1))} if quiet else None}

def held_select(contexts,bodies,expected):
 """Held-only/partial actual policy: retain a fitting current lens, never tighten."""
 if not expected or len(bodies)!=expected:return None
 rank={'3':0,'0':1,'4':2,'2':3};desired={}
 for source,c in contexts.items():
  if not c['healthy']:continue
  current=c['current']
  if current=='3':desired[source]='3';continue
  if not c['cacheUsable']:desired[source]='3';continue
  # Body outside/unknown broad cannot be certified within current narrow. For current
  # expected persons, choose the least broader calibrated FOV containing all.
  choices=[m for m in c['modes'] if m!='3' and rank[m]<=rank[current] and all(b.fitDecisions.get(source,{}).get(m) is True for b in bodies)]
  desired[source]=max(choices,key=lambda m:rank[m]) if choices else '3'
 return desired
if __name__=='__main__':
 from types import SimpleNamespace as O
 now=time.time();v={'observedAt':dt.datetime.fromtimestamp(now,dt.timezone.utc).isoformat(),'root':[0,0,0],'normal':[0,1,0],'velocity':[0,0],'bodyScale':2.,'covarianceXZ':[[.02,0],[0,.02]],'velocityCovarianceXZ':[[1,0],[0,1]],'points':[[0,1,0],[0,0,0]],'joints':{},'posture':'seated','quiet':True,'height':2}
 a=propagate(v,now+1);b=propagate(v,now+5);assert a['root']==b['root']==[0.,0.,0.] and b['covarianceXZ'][0][0]>a['covarianceXZ'][0][0] and a['covarianceXZ'][0][0]<.03
 m=propagate({**v,'velocity':[1,0],'posture':'upright','quiet':False},now+2);assert abs(m['root'][0]-2)<1e-5 and m['covarianceXZ'][0][0]>a['covarianceXZ'][0][0]
 c={'A':{'healthy':True,'cacheUsable':True,'current':'2','modes':{'3':1,'0':1,'4':1,'2':1}}};
 assert held_select(c,[O(fitDecisions={'A':{'2':True,'4':True}})],1)=={'A':'2'};assert held_select(c,[O(fitDecisions={'A':{'2':False,'4':True}})],1)=={'A':'4'};assert held_select(c,[O(fitDecisions={'A':{}})],1)=={'A':'3'};assert held_select(c,[],1) is None
 mem=BodyMemory();mem.update(1,{'x':v},{'x'});assert len(mem.missing(1,set()))==1;mem.update(0,{},set());assert not mem.missing(0,set());slow=propagate({**v,'velocity':[-.108,-.068],'posture':'unknown','quiet':False,'velocityBasis':'world-velocity-statistically-weak-image-interval-unavailable'},now+20);assert slow['credibleStationary'] and np.linalg.norm(slow['root'])<.3 and np.linalg.norm(slow['velocity'])<.001;print('held stationary uncertainty / moving trajectory / weak velocity bounded drift / maintain current / least widen / actual count change PASS')


