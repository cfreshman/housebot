"""Local occupancy-aware adaptive lens controller. Default observe-only; --apply explicit.
Uses upstream durable occupancy and independently validated per-mount optical cache.
No raw media archives, no user-specific room coordinates or forced permanent broad role.
"""
import argparse,datetime as dt,json,math,os,sys,time,subprocess,traceback
from pathlib import Path
import numpy as np
from occupancy_policy import Source,Mode,Body,Occupancy,select
from predictive_envelope import build as predictive_build
from velocity_evidence import resolve_velocity
from planning_lens import forecast_fit,valid_perimeters,current_inside_native
from lens_routes import learn as learn_routes,method as route_method
from lens_hysteresis import Hysteresis
from held_body import BodyMemory,propagate,held_select
from portal_proximity import approaching,native_pose_bounds,portal_roi,overlaps
from calibrate_source import Sweep,STATE,ROOT,atomic,state,status,log,stamp
sys.path.append(str(Path(__file__).parent/'world-lens-stage'));sys.path.insert(0,str(ROOT/'src'/'housebot'/'world'));sys.path.insert(0,str(ROOT/'src'/'housebot'/'runtime'))
from perception_scheduler import exclusive_resource
from optical_linear_lease import OpticalLinearLease,req_active
from broad_recovery import exact_ack,eligible_recovery,complete
BASE=STATE/'calibration';ACTIVATE=Path(__file__).parent/'world-lens-stage'/'activate-lens.py';PY=ROOT/'.venv-map'/'Scripts'/'python.exe';ACTPY=ROOT/'.venv'/'Scripts'/'python.exe'
SOURCE_IDS=('living','kitchen');RANK={'3':0,'0':1,'4':2,'2':3}
def load(p):
 try:return state(p)
 except (OSError,ValueError,RuntimeError,TypeError):return {}
def age(x):
 try:return time.time()-dt.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
 except (AttributeError,ValueError,TypeError):return 1e9
def fresh(doc,k='updatedAt',seconds=4):return -.5<=age(doc.get(k))<=seconds
def finite3(x):return isinstance(x,list) and len(x)==3 and all(isinstance(v,(int,float)) and math.isfinite(v) for v in x)
def cache_for(source):return load(BASE/('lens-cache-'+source+'.json'))
def cam_for(cache,mode):
 from camera_lens import cached_registration
 return cached_registration(cache,int(mode))
def read_epoch(source):return load(STATE/('camera-lens-epoch-'+source+'.json'))
def broad_pose_close(cache,cam,room):
 # A broad registration generation may change on verified mode restoration without physical movement.
 # Compare physical camera pose with cache anchor; the activation CLI rechecks actual optical match.
 a=cache.get('anchorLegacy',{});c=cam
 try:
  R=np.asarray(a['R_world_to_camera']);RR=np.asarray(c['R_world_to_camera']);angle=float(np.degrees(np.arccos(np.clip((np.trace(R@RR.T)-1)/2,-1,1))));C=np.asarray(a['position_display']);CC=np.asarray(c['position_display']);pts=np.asarray(room.get('room',{}).get('points',[]),float)
  # Point cloud may be sparse and encoded differently; use source-to-room track range if available.
  if pts.ndim!=2 or pts.shape[1]!=3:return angle<=2 and float(np.linalg.norm(C-CC))<=.15
  scale=max(.1,float(np.median(np.linalg.norm(pts-C,axis=1))));return angle<=2 and float(np.linalg.norm(C-CC))/scale<=.025
 except (KeyError,ValueError,TypeError):return False

def route_receipts():return [STATE/'adaptive-lens-controller.previous.log',STATE/'adaptive-lens-controller.pre-pts-recovery.log',STATE/'adaptive-lens-controller.pre-full-raster.log',STATE/'adaptive-lens-controller.pre-route-optimization.log',STATE/'adaptive-lens-controller.pre-peer-hysteresis.log',STATE/'adaptive-lens-controller.pre-body-persistence.log',STATE/'adaptive-lens-controller.stdout.log']

def measured_horizon():
 history,vals=learn_routes(route_receipts());expected=float(np.median(vals)) if len(vals)>=2 else 5.4
 return expected+.5,len(vals)
def optical_active(doc=None):
 path=STATE/'optical-sync'/'active.json'
 if doc is None and not path.is_file():return False
 d=load(path) if doc is None else doc
 stampMs=d.get('updatedAt') if isinstance(d,dict) else None
 freshScan=isinstance(stampMs,(int,float)) and not isinstance(stampMs,bool) and math.isfinite(stampMs) and -.5<=time.time()-stampMs/1000<=5
 return req_active(d) or (isinstance(d,dict) and d.get('schema')==1 and d.get('active') is True and d.get('scan') is True and freshScan)
def occupancy():
 d=load(STATE/'home-occupancy.json');e=d.get('expectedCount');n=d.get('visibleConfirmedCount');valid=isinstance(e,int) and not isinstance(e,bool) and e>=0 and isinstance(n,int) and not isinstance(n,bool) and n>=0 and fresh(d,'asOf',4) and d.get('worldEvidenceFresh') is True
 # Provisional event candidates do not change expected count: consumer never writes ledger.
 # Unresolved actual entry evidence should trigger broad search until observed count catches up.
 u=d.get('unresolvedCrossingCandidates');unresolved=int(u) if isinstance(u,int) else len(u) if isinstance(u,(list,dict)) else 0
 return Occupancy(e if valid else None,n if valid else 0,valid,valid),unresolved,d

def native_portal_sources(contexts,portals):
 from camera_lens import project_display
 B=np.asarray(load(BASE/'reference-display-transform.json')['basis']);affected=set()
 for s,c in contexts.items():
  g=c['guard'];e=c['epoch'];f=load(STATE/'feeds'/(s+'.json'));cam=load(BASE/(s+'-registration.json'))
  if not c['healthy'] or not g.get('validForWorldGeometry') or e.get('phase')!='settled' or age(f.get('observedAt'))>1.1:continue
  for portal in portals:
   if portal.get('status')!='verified-observed' or not portal.get('crossingEligible') or None not in portal.get('zoneSides',[]):continue
   corners=portal.get('corners',[])
   if len(corners)<3:continue
   try:uv,valid=project_display(corners,cam,B);roi=portal_roi(uv,valid)
   except Exception:continue
   if roi is None:continue
   if any(overlaps(native_pose_bounds(p),roi) for p in f.get('poseLandmarks',[])):affected.add(s)
 return affected

def make_bodies(room,projections,contexts,expected,horizon,portals=(),memoryCandidates=None):
 from camera_lens import project_display
 B=np.asarray(load(BASE/'reference-display-transform.json')['basis']);beliefs={x.get('trackId'):x for x in room.get('motionBeliefs',[]) if isinstance(x,dict)};tracks={x.get('trackId'):x for x in room.get('trackedPositions',[]) if isinstance(x,dict) and x.get('confirmed') and (x.get('observationState')=='observed' or (age(x.get('observedAt'))<=.65 and (x.get('missedSeconds') or 0)<=.45))};guard=room.get('registrationValidity',{});group={};witness={};bodyBasis={}
 for l in projections.get('layers',[]):
  tid=l.get('trackId');source=l.get('source');g=guard.get(source,{})
  if tid not in tracks or source not in contexts or age(l.get('observedAt'))>1.5 or l.get('registrationGeneration')!=g.get('registrationGeneration') or not g.get('validForWorldGeometry'):continue
  pts=[p for poly in l.get('polygons',[]) for p in poly.get('outer',[]) if finite3(p)]+[p for p in l.get('joints',[]) if finite3(p)]
  if len(pts)>=8:
   group.setdefault(tid,[]).extend(pts);bodyBasis[tid]='actual-world-projection';witness.setdefault(tid,[]).append({'source':source,'id':l.get('sourceObservationId'),'age':age(l.get('observedAt'))})
 # World-projection layer can be absent even with a genuine strong accepted
 # room-space rig and exact source registration. Use observed world joints as
 # footprint evidence, never fabricate depth from a 2D local detection alone.
 for tid,tr in tracks.items():
  if tid in group:continue
  rig=tr.get('rigPose') or {};regs=rig.get('sourceRegistration') or {};joints=rig.get('joints') or {};root=tr.get('position')
  if not isinstance(regs,dict) or not regs or not finite3(root) or age(rig.get('observedAt'))>.75 or not all(guard.get(s,{}).get('validForWorldGeometry') and guard[s].get('registrationGeneration')==g for s,g in regs.items()):continue
  if not str(rig.get('space','')).startswith('room-absolute') or not all(finite3(joints.get(k)) for k in ('head','neck','pelvis','left_0','right_0')):continue
  J=[np.asarray(v,float) for v in joints.values() if finite3(v)]
  if len(J)<8:continue
  shoulder=float(np.linalg.norm(np.asarray(joints['left_0'])-np.asarray(joints['right_0'])))
  if shoulder<=.05:continue
  # Actual observed joint envelope plus small measured shoulder-relative body
  # thickness, root, and head extent; explicit provisional silhouette fallback.
  rad=.10*shoulder;axes=np.eye(3)*rad;pts=[np.asarray(root,float)]+J
  pts=[x.tolist() for x in pts]+[(x+d).tolist() for x in J for d in list(axes)+list(-axes)]
  receipt=tr.get('observationId');ids=(beliefs.get(tid,{}).get('sourceObservationIds') or [])
  if tr.get('observationState')!='observed' and receipt not in ids:continue
  group[tid]=pts;bodyBasis[tid]='observed-world-rig-provisional-footprint';witness[tid]=[{'source':s,'id':receipt if len(regs)==1 else None,'age':age(rig.get('observedAt'))} for s in regs]
 bodies=[];diagnostics=[]
 for tid,pts in group.items():
  belief=beliefs.get(tid,{});velocity=belief.get('velocityXZ');cov=belief.get('covarianceXZ');ids=set(belief.get('sourceObservationIds') or []);actualWitness=[w for w in witness[tid] if w['age']<=.65 and w['id'] in ids];confident=(belief.get('state')=='observed' or (isinstance(belief.get('evidenceAgeMs'),(int,float)) and belief['evidenceAgeMs']<=450 and bool(actualWitness))) and isinstance(velocity,list) and len(velocity)==2 and isinstance(cov,list) and bool(actualWitness or tracks[tid].get('observationState')=='observed')
  if not confident:continue
  try:
   track=tracks[tid];rig=track.get('rigPose') or {};joints=rig.get('joints') or {};root=track.get('position');filtered=belief.get('position');floor=room['room']['floor'];normal=floor['plane']['normal'];outlines=floor.get('outlines',[]);outline=max(outlines,key=len) if outlines else None
   velocity,velocityEvidence=resolve_velocity(belief,guard)
   rootObserved=root; root=filtered if finite3(filtered) and isinstance(belief.get('evidenceAgeMs'),(int,float)) and belief['evidenceAgeMs']<=450 else root; shifted=(np.asarray(pts)+np.asarray(root)-np.asarray(rootObserved)).tolist() if finite3(rootObserved) and finite3(root) else pts; points,info=predictive_build(shifted,joints,root,normal,velocity,cov,horizon,outline,motion_hint=velocityEvidence.get('motionHint'));info['velocityEvidence']=velocityEvidence;info['groundReference']={'filteredPosition':root,'observedPosition':rootObserved,'velocityXZ':belief.get('velocityXZ'),'velocityCovarianceXZ':belief.get('velocityCovarianceXZ'),'covarianceXZ':cov,'observedAt':belief.get('observedAt'),'predictedAt':belief.get('predictedAt'),'sourceObservationIds':list(ids),'floorNormal':normal}
   if points is None:continue
   rootPath=info.pop('rootEnvelope',[]);near=approaching(rootPath,info.get('bodyScale'),portals);diag={'portalApproach':[{'portalId':z['portalId'],'minimumDistanceBodyLengths':z['minimumDistanceBodyLengths']} for z in near],'portalSources':[],'trackId':str(tid),'bodyFootprintBasis':bodyBasis.get(tid),'freshSupportingSources':sorted(set(w['source'] for w in witness[tid])),'exactReceiptSources':sorted(set(w['source'] for w in actualWitness)),**info};diagnostics.append(diag)
  except (KeyError,ValueError,TypeError,np.linalg.LinAlgError):continue
  eligible={};boxes={};fitDecisions={};frameCoverage={};currentWorldCoverage={}
  for source,c in contexts.items():
   eligible[source]=None;boxes[source]={};fitDecisions[source]={};frameCoverage[source]={};currentWorldCoverage[source]={};cache=c['cache']
   if not cache or not c['cacheUsable']:continue
   try:
    broad=cam_for(cache,'3');uv,valid=project_display(points,broad,B);uv=np.asarray(uv);valid=np.asarray(valid,dtype=bool).reshape(-1)
    currentUV,currentValid=project_display(pts,broad,B);currentValid=np.asarray(currentValid,bool).reshape(-1)
   except Exception:continue
   if len(valid)!=len(points) or uv.shape!=(len(points),2):continue
   # Actual current shared world body's visibility, not future envelope eligibility.
   # Partial visibility is still relevant; forecast containment decides if it fits.
   eligible[source]=True if np.any(currentValid) else None
   if np.all(valid):
    lo=uv.min(0);hi=uv.max(0);boxes[source]['3']=(float(lo[0]),float(lo[1]),float(hi[0]),float(hi[1]))
   perimeters=load(BASE/('lens-perimeters-'+source+'.json'))
   for m in c['modes']:
    if m=='3':continue
    result=forecast_fit(uv,valid,perimeters,m,cache);fitDecisions[source][m]=result['fits'];frameCoverage[source][m]=result
    if tracks[tid].get('observationState')=='observed' and finite3(tracks[tid].get('position')):currentWorldCoverage[source][m]=forecast_fit(currentUV,currentValid,perimeters,m,cache)
    # If an actual shared body is still within the current frame and latest
    # velocity evidence is statistically weak/quiet, uncertainty alone is not
    # evidence of leaving. Test the expected directional path without expanding
    # covariance as a hypothetical walking footprint. Tightening still uses
    # measured full uncertainty; any genuine corroborated movement keeps it.
    weakBasis=velocityEvidence.get('velocityBasis') in ('quiet-image-and-statistically-unsupported-world-velocity','world-velocity-statistically-weak-image-interval-unavailable')
    if m==c['current'] and not result['fits'] and weakBasis and info.get('speedBodyLengthsPerSecond',1)<.12 and currentWorldCoverage[source].get(m,{}).get('insideEstimatedRaster') is True:
     N=np.asarray(normal,float);N=N/np.linalg.norm(N);vx,vz=velocity;delta=np.asarray([vx,-(N[0]*vx+N[2]*vz)/max(.3,N[1]),vz])*horizon;shape=np.asarray(shifted,float);path=np.concatenate([shape+delta*f for f in (0.,.25,.5,.75,1.)],axis=0);pu,pok=project_display(path,broad,B);expectedPath=forecast_fit(pu,pok,perimeters,m,cache)
     if expectedPath.get('insideEstimatedRaster') is True:
      fitDecisions[source][m]=True;frameCoverage[source][m]={**result,'fits':True,'expandedUncertaintyFits':False,'expectedPathClearancePx':expectedPath.get('minClearancePx'),'reason':'weak-motion-expected-current-body-path-within-current-raster'}
    # Legacy central model bounds remain diagnostics only; actual eligibility is full raster above.
    try:
     v,mok=project_display(points,cam_for(cache,m),B)
     if np.all(mok):lo=v.min(0);hi=v.max(0);boxes[source][m]=(float(lo[0]),float(lo[1]),float(hi[0]),float(hi[1]))
    except Exception:pass
  if near:
   covered=set()
   for source,c in contexts.items():
    if not c['cacheUsable']:continue
    for z in near:
     corners=z['corners'];
     if len(corners)<3:continue
     try:
      _,ok=project_display(corners,cam_for(c['cache'],'3'),B)
      if np.any(ok):covered.add(source)
     except Exception:pass
   diag['portalSources']=sorted(covered or set(contexts))
  diag.update(broadEligibility=eligible,projectedModeBounds=boxes,fullRasterCoverage=frameCoverage,currentWorldFrameCoverage=currentWorldCoverage,worldObservationAt=tracks[tid].get('observedAt'),worldObservationIds=sorted(ids));bodies.append(Body(str(tid),eligible,boxes,True,fitDecisions))
  if memoryCandidates is not None and tracks[tid].get('observationState')=='observed' and age(tracks[tid].get('observedAt'))<=.75 and ids:
   h=float(np.max((np.asarray(shifted)-np.asarray(root))@np.asarray(normal)));hint=velocityEvidence.get('motionHint') or {};memoryCandidates[str(tid)]={'root':root,'points':shifted,'joints':{k:v for k,v in joints.items() if finite3(v)},'normal':normal,'velocity':velocity,'covarianceXZ':cov,'velocityCovarianceXZ':belief.get('velocityCovarianceXZ'),'observedAt':tracks[tid].get('observedAt'),'sourceObservationIds':sorted(ids),'supportingSources':diag['freshSupportingSources'],'bodyScale':info['bodyScale'],'height':h,'posture':info.get('posture'),'quiet':bool(hint.get('quiet')),'quietSources':hint.get('quietSources',0),'velocityBasis':velocityEvidence.get('velocityBasis'),'velocityMahalanobisSquared':velocityEvidence.get('velocityMahalanobisSquared'),'outline':outline}
 return bodies,diagnostics

def held_projection(records,contexts,horizon,nativeVisible=False):
 from camera_lens import project_display
 B=np.asarray(load(BASE/'reference-display-transform.json')['basis']);out=[];diagnostics=[]
 for tid,memory in records:
  try:
   q=propagate(memory);P,_=predictive_build(q['points'],q['joints'],q['root'],memory['normal'],q['velocity'],q['covarianceXZ'],horizon,memory.get('outline'),motion_hint=q.get('motionHint'))
   rate=float(np.linalg.norm(q['velocity'])/q['bodyScale']);credibleStationary=q['credibleStationary'];expectedP,_=predictive_build(q['points'],q['joints'],q['root'],memory['normal'],q['velocity'],memory['covarianceXZ'],horizon,memory.get('outline'),motion_hint=q.get('motionHint')) if credibleStationary and nativeVisible else (None,None)
   if P is None:continue
   fit={};eligible={};coverage={}
   for s,c in contexts.items():
    fit[s]={};coverage[s]={};eligible[s]=None
    if not c['cacheUsable']:continue
    uv,ok=project_display(P,cam_for(c['cache'],'3'),B);per=load(BASE/('lens-perimeters-'+s+'.json'));eligible[s]=True if np.any(ok) else None
    for m in c['modes']:
     if m=='3':continue
     f=forecast_fit(uv,ok,per,m,c['cache']);fit[s][m]=f['fits'];coverage[s][m]=f
     if expectedP is not None and m==c['current'] and not f['fits']:
      eu,eo=project_display(expectedP,cam_for(c['cache'],'3'),B);expect=forecast_fit(eu,eo,per,m,c['cache']);
      if expect.get('insideEstimatedRaster') is True:fit[s][m]=True;coverage[s][m]={**f,'fits':True,'reason':'credible-stationary-expected-body-in-current-frame-with-independent-native-presence','expandedUncertaintyFits':False,'expectedPathClearancePx':expect.get('minClearancePx')}
   out.append(Body(tid,eligible,{},False,fit));diagnostics.append({'trackId':tid,'state':'held-world-prediction','lastObservedAt':q['observedAt'],'ageSeconds':q['ageSeconds'],'sourceObservationIds':q['sourceObservationIds'],'supportingSources':q['supportingSources'],'predictedGroundPosition':q['root'],'velocityXZ':q['velocity'],'lastObservedVelocityXZ':q['lastObservedVelocity'],'covarianceXZ':q['covarianceXZ'],'uncertaintyGrowthPerSecond':q['uncertaintyGrowthPerSecond'],'bodyHeight':q['height'],'posture':q['posture'],'credibleStationary':credibleStationary,'independentNativePresence':nativeVisible,'fullRasterCoverage':coverage,'note':'Retained last actual world body, prediction only; cannot tighten or change occupancy.'})
  except (KeyError,TypeError,ValueError,np.linalg.LinAlgError):continue
 return out,diagnostics

class Controller:
 def __init__(self,apply=False):self.apply=apply;self.lastSwitch={s:-1e9 for s in SOURCE_IDS};self.stableSince={s:None for s in SOURCE_IDS};self.nextCalibration={s:0 for s in SOURCE_IDS};self.seq=0;self.lastUnresolved=None;self.entryUncertainUntil=0;self.cacheInvalidated={};self.cacheHashes={};self.fitVotes={};self.portalGraphVersion=None;self.portals=[];self.mountProofs={};self.hysteresis=Hysteresis(30.,1.);self.bodyMemory=BodyMemory();self.opticalLens=OpticalLinearLease(STATE,self.change,log)
 def context(self):
  room=load(STATE/'station-room.json');guard=load(STATE/'camera-registration-validity.json').get('sources',{});health=load(STATE/'perception-health.json').get('sources',{});contexts={};now=time.monotonic()
  for s in SOURCE_IDS:
   e=read_epoch(s);h=health.get(s,{}) or {};g=guard.get(s,{}) or {};c=cache_for(s);cam=load(BASE/(s+'-registration.json'));current=str(e.get('requestedMode',3)) if e.get('phase')=='settled' else '3';healthy=bool(h.get('feedFresh') and (h.get('feedAgeMs') or 0)<2500 and not (STATE/('camera-recovery-'+s+'-maintenance.json')).exists());stable=healthy and g.get('validForWorldGeometry') and g.get('motionStatus')=='stable';hash0=c.get('receiptSha256');knownMount=(cam.get('lensCalibration') or {}).get('mountRevision')==c.get('mountRevision') and bool(c.get('mountRevision'));sameAnchor=cam.get('registeredAt')==c.get('anchorLegacy',{}).get('registeredAt');
   if self.cacheHashes.get(s)!=hash0:self.cacheHashes[s]=hash0
   if healthy and e.get('phase')=='settled' and now-self.lastSwitch[s]>8 and (g.get('relocalizeRequested') or (g.get('motionStatus') in ('moved','relocated'))):self.cacheInvalidated[s]=True
   if healthy and not g.get('relocalizeRequested') and self.cacheInvalidated.get(s) and exact_ack(e,cam,g,c):
    self.cacheInvalidated.pop(s,None);log('adaptive-cached-broad-acknowledged',source=s,epoch=e['epoch'],generation=cam['registeredAt'])
   if hash0 and current=='3' and stable and not (sameAnchor or knownMount) and not self.cacheInvalidated.get(s):
    key=(s,cam.get('registeredAt'),hash0);same=self.mountProofs.get(key)
    if same is None:
     try:
      sys.path.insert(0,str(ROOT/'src'/'housebot'/'perception'));from camera_motion import CameraMotion
      import cv2
      a=cv2.imread(str(BASE/c['anchorLegacy']['keyframe']));b=cv2.imread(str(BASE/cam['keyframe']));cm=CameraMotion(BASE);proof=cm.compare(cm.features(cv2.cvtColor(a,cv2.COLOR_BGR2RGB)),cm.features(cv2.cvtColor(b,cv2.COLOR_BGR2RGB)));same=bool(proof.get('status')=='stable' and proof.get('inliers',0)>=100 and proof.get('coverageCells',0)>=6 and proof.get('globalShiftPx640',99)<=3 and broad_pose_close(c,cam,room));log('mount-reference-proof',source=s,sameMount=same,staticInliers=proof.get('inliers'),shiftPx640=proof.get('globalShiftPx640'))
     except Exception:same=False
     self.mountProofs[key]=same
    if not same:self.cacheInvalidated[s]=True
   usable=bool(c.get('entries') and not self.cacheInvalidated.get(s) and (knownMount or sameAnchor or broad_pose_close(c,cam,room)));modes={};
   if usable:
    for k,v in c['entries'].items():
     if k in RANK and v.get('validated'):modes[k]=Mode(k,RANK[k],True)
   modes.setdefault('3',Mode('3',0,True));
   if current not in modes:modes[current]=Mode(current,RANK.get(current,0),False)
   if stable:
    if self.stableSince[s] is None:self.stableSince[s]=now-30 if usable and g.get('stableObservations',0)>=35 else now
   elif now-self.lastSwitch[s]>8:self.stableSince[s]=None
   can_tighten=stable and usable
   contexts[s]={'epoch':e,'health':h,'guard':g,'cache':c,'cacheUsable':usable,'modes':modes,'current':current,'healthy':healthy,'stable':stable,'canTighten':can_tighten}
  return room,contexts
 def change(self,source,mode):
  s=Sweep(source);s.require_peer=mode!='3';m=int(mode);assert not s.maintenance.exists(),'maintenance in progress';atomic(s.maintenance,{'source':source,'state':'paused-for-adaptive-lens-change','at':stamp()});success=False
  try:
   cache=cache_for(source);previous=str(read_epoch(source).get('requestedMode'));routes,_=learn_routes(route_receipts());route=route_method(routes,source,previous,mode)
   log('adaptive-route',source=source,previousMode=previous,requestedMode=m,method=route)
   if route=='stop-start':actual,frames,epoch=s.change(m,cache)
   else:
    try:actual,frames,epoch=s.hot_change(m,cache)
    except Exception as e:
     if isinstance(e,(PermissionError,FileNotFoundError)):raise
     log('hot-fallback',source=source,requestedMode=m,error=type(e).__name__,failureLocation=[(Path(x.filename).name,x.lineno,x.name) for x in traceback.extract_tb(e.__traceback__)[-2:]]);actual,frames,epoch=s.change(m,cache)
   expected=cache_for(source).get('entries',{}).get(mode,{}).get('reportedMode',3 if mode=='3' else None)
   if actual!=expected:raise RuntimeError('reported optical mode differs from cache')
   cp=subprocess.run([str(ACTPY),str(ACTIVATE),'--source',source,'--epoch',epoch['epoch']],capture_output=True,text=True,timeout=35)
   if cp.returncode:raise RuntimeError('calibration activation rejected')
   receipt=json.loads(cp.stdout.strip().splitlines()[-1]);generation=receipt.get('generation');assert receipt.get('activated') and generation,'activation receipt missing'
   deadline=time.monotonic()+12
   while time.monotonic()<deadline:
    g=load(STATE/'camera-registration-validity.json').get('sources',{}).get(source,{})
    if g.get('validForWorldGeometry') and g.get('registrationGeneration') and g.get('markerGeneration')==g.get('registrationGeneration') and g.get('poseGeneration')==g.get('registrationGeneration') and abs(dt.datetime.fromisoformat(g['registrationGeneration']).timestamp()-dt.datetime.fromisoformat(generation).timestamp())<.01:break
    time.sleep(.3)
   else:raise RuntimeError('world geometry acknowledgement missing')
   success=True;log('adaptive-switch',source=source,requestedMode=m,reportedMode=actual,epoch=epoch['epoch'])
  except Exception as e:
   log('adaptive-switch-failed',source=source,requestedMode=m,error=type(e).__name__,failureLocation=[(Path(x.filename).name,x.lineno,x.name) for x in traceback.extract_tb(e.__traceback__)[-2:]]);s.require_peer=False
   try:
    if status(s.c)==(3,1,2) and read_epoch(source).get('phase')=='settled' and read_epoch(source).get('requestedMode')==3:
     frames=s.collect(time.time()-.1,2);epoch=read_epoch(source);success=True;log('adaptive-broad-already-active',source=source,epoch=epoch['epoch'])
    else:
     actual,frames,epoch=s.change(3);assert actual==3;log('adaptive-broad-restored',source=source,epoch=epoch['epoch']);success=True
    # Ordinary broad relocalizer or verified cache activation may restore world geometry.
    subprocess.run([str(ACTPY),str(ACTIVATE),'--source',source,'--epoch',epoch['epoch']],capture_output=True,text=True,timeout=35)
   except Exception as e:log('adaptive-restore-failed',source=source,error=type(e).__name__,failureLocation=[(Path(x.filename).name,x.lineno,x.name) for x in traceback.extract_tb(e.__traceback__)[-2:]])
  finally:
   if success:s.maintenance.unlink(missing_ok=True)
   self.lastSwitch[source]=time.monotonic()
 def broad_ack(self,source):
  e=read_epoch(source);reg=load(BASE/(source+'-registration.json'));g=load(STATE/'camera-registration-validity.json').get('sources',{}).get(source,{});cache=cache_for(source)
  return not g.get('relocalizeRequested') and exact_ack(e,reg,g,cache)
 def recover_broad(self,source):
  e=read_epoch(source);reg=load(BASE/(source+'-registration.json'));cache=cache_for(source)
  if self.broad_ack(source):return True
  if eligible_recovery(e,reg,cache):
   cp=subprocess.run([str(ACTPY),str(ACTIVATE),'--source',source,'--epoch',e['epoch']],capture_output=True,text=True,timeout=35)
   if cp.returncode:log('adaptive-cached-broad-proof-rejected',source=source,epoch=e['epoch']);return False
  elif (reg.get('lensCalibration') or {}).get('epoch')!=e.get('epoch'):return False
  end=time.monotonic()+12
  while time.monotonic()<end:
   if read_epoch(source).get('epoch')!=e.get('epoch'):return False
   if self.broad_ack(source):return True
   time.sleep(.3)
  return False
 def tick(self):
  room,ctx=self.context();leasePause=False
  if self.apply:
   leasePause,commanded=self.opticalLens.tick(ctx,bool(load(BASE/'lens-runtime-ready.json').get('ready')))
   if commanded:return
  count,unresolvedCount,raw=occupancy();now=time.monotonic()
  # Provisional portal crossings never block framing; expected count and credible body evidence govern.
  self.lastUnresolved=unresolvedCount;unresolved=False
  gv=raw.get('graphVersion')
  if gv and gv!=self.portalGraphVersion:
   graph=load(STATE/'zone-world-state.json').get('graph',{})
   if graph.get('version')==gv:self.portals=graph.get('portals',[]);self.portalGraphVersion=gv
  p=load(STATE/'person-projections.json');world=fresh(room) and (room.get('calibration') or {}).get('state')!='unregistered';bodies=[];bodyDiagnostics=[];memoryCandidates={};heldDiagnostics=[];horizon,switchSamples=measured_horizon()
  try:
   if world and count.fresh:bodies,bodyDiagnostics=make_bodies(room,p,ctx,count.expected,horizon,self.portals,memoryCandidates)
  except Exception as e:log('projection-unavailable',error=type(e).__name__)
  sources=[Source(s,'3',c['current'],c['modes'],c['healthy'],c['canTighten'] and all(x['healthy'] for x in ctx.values())) for s,c in ctx.items()];desired,reason=select(sources,bodies,count,world_fresh=world,unresolved_entry=unresolved)
  # Actual complete count is durable in occupancy, not invalidated by a pose gap.
  # Maintain only accepted anonymous body memory; no synthetic current detection.
  if count.fresh and count.expected is not None:
   actualIds={b.id for b in bodies};self.bodyMemory.update(count.expected,memoryCandidates,actualIds)
   if count.expected>0 and len(bodies)<count.expected and count.observed<=count.expected:
    held,heldDiagnostics=held_projection(self.bodyMemory.missing(count.expected,actualIds),ctx,horizon,count.observed==count.expected)
    combined=bodies+held;proposal=held_select(ctx,combined,count.expected)
    if proposal is not None:desired=proposal;reason='retain-current-lens-while-held-world-body-fits-predicted-raster'
  portalSources=set(s for d in bodyDiagnostics for s in d.get('portalSources',[]));nativePortalSources=set()
  try:nativePortalSources=native_portal_sources(ctx,self.portals);portalSources|=nativePortalSources
  except Exception as e:log('native-portal-gate-error',error=type(e).__name__)
  # A cache-invalid current narrow source must widen independently even if peer failed.
  for s,c in ctx.items():
   if c['healthy'] and (not c['cacheUsable'] or (not c['stable'] and now-self.lastSwitch[s]>8)):desired[s]='3'

  # Same exact recommendation for 30 seconds narrower, one second wider;
  # directions. Current-frame solid remains independent and immediate.
  rawDesired=dict(desired);decisionTiming={};opticalPause=optical_active() or leasePause
  for s,c in ctx.items():
   # Known count mismatch or verified geometry produces a real broad recommendation;
   # unavailable stale source/occupancy itself cannot accumulate eligible duration.
   valid=bool(not opticalPause and c['healthy'] and count.fresh and fresh(room) and rawDesired.get(s) in RANK)
   desired[s],decisionTiming[s]=self.hysteresis.tick(s,c['current'],rawDesired.get(s),RANK,now,valid,stamp())
  if opticalPause:reason='optical-camera-sync-active-actuation-paused'
  visual={}
  for s,c in ctx.items():
   q=current_inside_native(load(STATE/'feeds'/(s+'.json')),c['epoch'],c['cache'],load(BASE/('lens-perimeters-'+s+'.json')),s,c['current']);n=q.get('nextRequestedMode');relevant=[b for b in bodies if b.broad_eligibility.get(s) is not False];
   q['predictedEligible']=all(b.fitDecisions.get(s,{}).get(n) is True for b in relevant) if n and relevant and len(bodies)==count.expected and count.observed==count.expected else None
   # Current body from any validated camera is independently eligible to make the
   # next outline solid, even if destination has no native detection. No forecast,
   # occupancy, dwell or boundary uncertainty margin on current geometry.
   shared=[d for d in bodyDiagnostics if d.get('currentWorldFrameCoverage',{}).get(s,{}).get(n,{}).get('insideEstimatedRaster') is not None and age(d.get('worldObservationAt'))<=.75 and d.get('worldObservationIds')]
   if shared and all(d['currentWorldFrameCoverage'][s][n]['insideEstimatedRaster'] for d in shared):
    per=load(BASE/('lens-perimeters-'+s+'.json'));wids=sorted(set(i for d in shared for i in d.get('worldObservationIds',[])));ss=sorted(set(i for d in shared for i in d.get('freshSupportingSources',[])))
    q.update(currentInsideNextLens=True,currentInsideNextLensEvidence={'observedAt':max(d['worldObservationAt'] for d in shared),'sourceSha256':None,'epoch':c['epoch']['epoch'],'boundaryReceiptSha256':per.get('receiptSha256'),'poseCount':len(shared),'sourceObservationIds':wids,'supportingSources':ss,'destinationRegistrationGeneration':c['guard'].get('registrationGeneration'),'minimumClearancePx':min(d['currentWorldFrameCoverage'][s][n]['minClearancePx'] for d in shared),'basis':'actual-current-shared-world-body-projection'})
   visual[s]=q
  doc={'schema':1,'at':stamp(),'apply':self.apply,'opticalCalibrationActive':opticalPause,'actuationPaused':opticalPause,'expectedCount':count.expected,'visibleConfirmedCount':count.observed,'mappedObservedCount':raw.get('observedInsideCount'),'cameraVisibleCounts':raw.get('cameraVisibleCounts'),'occupancyFresh':count.fresh,'unresolvedEntry':unresolved,'actualBodies':len(bodies),'heldBodies':len(heldDiagnostics),'heldBodyMotion':heldDiagnostics,'predictiveHorizonSeconds':horizon,'switchLatencySamples':switchSamples,'switchHorizonBasis':'median of actual successful chosen-mode first-new-frame times + 500ms processing','bodyMotion':bodyDiagnostics,'portalApproachSources':sorted(portalSources),'nativePortalOverlapSources':sorted(nativePortalSources),'reason':reason,'sources':{s:{'currentRequestedMode':c['current'],'desiredRequestedMode':desired.get(s),'healthy':c['healthy'],'stable':c['stable'],'canTighten':c['canTighten'],'cacheUsable':c['cacheUsable'],'calibratedModes':[m for m,x in c['modes'].items() if x.calibrated],'recommendedRequestedMode':rawDesired.get(s),**decisionTiming[s],**visual[s]} for s,c in ctx.items()}}
  atomic(STATE/('adaptive-lens-policy.json' if self.apply else 'adaptive-lens-predictive-shadow.json'),doc)
  if self.apply:
   if opticalPause or optical_active():return
   if not load(BASE/'lens-runtime-ready.json').get('ready'):return
   changes=[s for s,m in desired.items() if m!=ctx[s]['current'] and ctx[s]['healthy']]
   if changes:
    # Restore/widen before narrowing; never issue both commands concurrently.
    s=min(changes,key=lambda s:(desired[s]!='3',RANK.get(desired[s],0)))
    decision={'schema':1,'at':doc['at'],'source':s,'fromMode':ctx[s]['current'],'targetMode':desired[s],'reason':reason,'expectedCount':count.expected,'visibleCount':count.observed,'actualBodies':len(bodies),'heldBodies':len(heldDiagnostics),'heldBodyMotion':heldDiagnostics,'horizonSeconds':horizon,'sources':doc['sources'],'bodyMotion':bodyDiagnostics}
    ledger=STATE/'adaptive-lens-switch-decisions.jsonl'
    try:
     if ledger.exists() and ledger.stat().st_size>2_000_000:
      old=ledger.read_text(encoding='utf8').splitlines()[-250:];tmp=ledger.with_suffix('.compact.tmp');tmp.write_text('\n'.join(old)+'\n',encoding='utf8');os.replace(tmp,ledger)
     with ledger.open('a',encoding='utf8') as f:f.write(json.dumps(decision,separators=(',',':'),allow_nan=False)+'\n')
    except (OSError,ValueError,TypeError):pass
    self.change(s,desired[s]);return
   # True physical move or uncalibrated mount: broad first, stable 30 s then sequential sweep.
   for s,c in ctx.items():
    if c['current']!='3' or not c['healthy'] or c['cacheUsable'] or not c['stable'] or self.stableSince[s] is None or now-self.stableSince[s]<30 or now<self.nextCalibration[s]:continue
    if any(not x['healthy'] for x in ctx.values()):continue
    self.nextCalibration[s]=now+180;log('adaptive-mount-calibration-start',source=s)
    cp=subprocess.run([str(PY),str(Path(__file__).parent/'calibrate_source.py'),'--source',s,'--dwell','1'],capture_output=True,text=True,timeout=180)
    receipts=[line.split(' ',1)[1] for line in cp.stdout.splitlines() if line.startswith('receipt ')]
    if cp.returncode or not receipts:log('adaptive-calibration-failed',source=s);return
    receipt=Path(__file__).parent/receipts[-1]
    # If the physical mount never moved, verify the old broad anchor against current
    # optical pixels and wait for current pose/marker/world generation before reuse.
    # Complete proven cache already has all modes; importing would change mountRevision.
    if self.recover_broad(s) and complete(cache_for(s)):
     self.cacheInvalidated.pop(s,None);log('adaptive-calibration-existing-mount-restored',source=s,epoch=read_epoch(s).get('epoch'));return
    for _ in range(12):
     check=subprocess.run([str(ACTPY),str(ACTIVATE),'--import',str(receipt)],capture_output=True,text=True,timeout=35)
     if check.returncode==0:
      log('adaptive-calibration-imported',source=s,receipt=receipt.name)
      e=read_epoch(s)
      if e.get('phase')=='settled' and e.get('requestedMode')==e.get('readbackMode')==3:
       activated=subprocess.run([str(ACTPY),str(ACTIVATE),'--source',s,'--epoch',e['epoch']],capture_output=True,text=True,timeout=35)
       if activated.returncode==0 and self.recover_broad(s):self.cacheInvalidated.pop(s,None);log('adaptive-calibration-new-mount-acknowledged',source=s,epoch=e['epoch'])
      subprocess.run([str(PY),str(Path(__file__).parent/'lens_perimeters.py')],capture_output=True,text=True,timeout=35);break
     time.sleep(2)
    return
 def run(self):
  if self.apply and not load(BASE/'lens-runtime-ready.json').get('ready'):raise SystemExit('model-aware world runtime not ready')
  with exclusive_resource(STATE/'runtime-leases'/'adaptive-lens-controller.lock') as held:
   if not held:raise SystemExit('existing adaptive-lens controller')
   while True:
    try:self.tick()
    except Exception as e:log('policy-error',error=type(e).__name__)
    time.sleep(.45)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--once',action='store_true');a=p.parse_args();c=Controller(a.apply);c.tick() if a.once else c.run()































