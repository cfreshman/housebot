"""Independent camera calibration authority based on exact raw snapshots.
No human pose/model/stream dependency. Uses established same-view ORB and fixed-intrinsics
COLMAP PnP with disjoint held-outs. Publishes camera-only validity; never pose geometry.
"""
from pathlib import Path
import datetime as dt,hashlib,json,os,re,subprocess,sys,time,threading
from concurrent.futures import ThreadPoolExecutor
import cv2,numpy as np
sys.path.insert(0,str(Path(__file__).parents[1]/'perception'))
from camera_motion import CameraMotion,lens_motion_gate
from lens_trial_guard import lens_trial
from stable_refinement_queue import StableQueue,ready as stable_ready,match_pair as stable_match_pair
from camera_transform import accepted_transform,observation_transform
STATE=Path(__file__).parents[3]/'state'
cv2.setNumThreads(1)
def stamp(v):
 try:return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
 except (AttributeError,ValueError,TypeError):return None
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def read(p):
 try:return json.loads(Path(p).read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return {}
def digest(b):return hashlib.sha256(b).hexdigest()
def atom(p,b):
 p=Path(p);tmp=p.with_name(p.name+'.'+str(os.getpid())+'.tmp')
 tmp.write_bytes(b)
 for _ in range(10):
  try:tmp.replace(p);return
  except PermissionError:time.sleep(.03)
 raise OSError('atomic replace failed')
def jsonatom(p,x):atom(p,json.dumps(x,separators=(',',':'),allow_nan=False).encode())
def publish_qualified_frame(root,source,meta,raw,status):
 # One replaceable exact registration input. No new camera/decode or history.
 if not re.fullmatch('[A-Za-z0-9_-]{1,80}',source):return None
 if not status.get('validCameraGeometry') or status.get('state')!='registered':return None
 if not isinstance(meta.get('captureClock'),dict):return None
 if meta.get('source')!=source or meta.get('sha256')!=status.get('frameSha256') or meta.get('observedAt')!=status.get('observedAt') or digest(raw)!=meta['sha256']:return None
 folder=root/'calibration'/'qualified-frame-latest';folder.mkdir(parents=True,exist_ok=True)
 jpg=folder/f'{source}.jpg';doc=folder/f'{source}.json'
 # Publish bytes before metadata before the public authority status.
 if read(doc)!=meta or not jpg.is_file():
  atom(jpg,raw);jsonatom(doc,meta)
 return {'frameSha256':meta['sha256'],'observedAt':meta['observedAt']}

def external_sources(root):
 # Same registered sensor catalog used by live sensing; no camera-name conventions.
 stage=Path(__file__).parents[3]/"research"/"question-loop-stage"
 if str(stage) not in sys.path:sys.path.insert(0,str(stage))
 from browser_sensor_registry import sources as registered
 return {r["id"]:r for r in registered(root,"camera")}
def fresh(root,s):
 if s in external_sources(root):
  from external_camera_ring import latest
  row=latest(s,age=2.5)
  if row:
   _,m,b=row
   if m.get("source")==s and m.get("sha256")==digest(b) and stamp(m.get("observedAt")) is not None:return m,b
  return None
 f=root/'segmentation-input'/f'{s}.json';j=f.with_suffix('.jpg')
 try:
  a=read(f);raw=j.read_bytes();b=read(f);t=stamp(b.get('observedAt'))
  if a==b and b.get('source')==s and b.get('input')=='unannotated native-frame snapshot' and b.get('sha256')==digest(raw) and t is not None and -.5<=time.time()-t<=2.5:return b,raw
 except (OSError,ValueError,TypeError):pass
 return None
def image(raw):
 a=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
 if a is None:raise ValueError('invalid image')
 return cv2.cvtColor(a,cv2.COLOR_BGR2RGB)
def good(q):
 # Exact existing independently held-out broad normal-light promotion quality gate.
 return q.get('heldoutBeforePnP') is True and q.get('registered_points',0)>=18 and q.get('heldout',0)>=6 and q.get('heldout',0)/max(1,q.get('heldoutMatches',0))>=.15 and q.get('trainingCoverageCells',0)>=4 and q.get('heldoutCoverageCells',0)>=3 and q.get('trainingMedianReprojectionPx',999)<6 and q.get('median_reprojection_px',999)<6 and q.get('p90_reprojection_px',999)<14
def established(reg):
 return bool(reg.get('registeredAt') and reg.get('keyframe') and (reg.get('lensCalibration') or {}).get('validated') is True and isinstance(reg.get('R_world_to_camera'),list))
def sources(root):
 seen=set()
 for c in read(root/'station-room.json').get('cameras',[]):
  s=c.get('id')
  if isinstance(s,str) and re.fullmatch('[A-Za-z0-9_-]{1,80}',s) and s not in seen:seen.add(s);yield s
 for s in external_sources(root):
  if s not in seen:seen.add(s);yield s
def selection(root,s,reg):
 if reg.get('opticalModel',{}).get('kind')=='pinhole-radial-v1' and s in external_sources(root):
  # Fixed optics are independent of transport stream epochs. Never counterfeit a GoPro mode.
  return {'source':s,'epoch':reg.get('lensCalibration',{}).get('epoch'),'phase':'settled','kind':'registered-fixed-optics'},False
 ep=read(root/f'camera-lens-epoch-{s}.json')
 return ep, bool(ep.get('source')==s and ep.get('phase')=='settled' and ep.get('requestedMode')==ep.get('readbackMode')==3 and not (lens_trial(root,s,for_relocalizer=True) or {}).get('active') and not reg.get('lensModel'))
def save_quality(root,s,meta,epoch,regBytes,proposal,detail,reason,promoted=False):
 try:
  from registration_quality import store
  published=(root/'calibration'/f'{s}-registration.json').read_bytes() if promoted else None
  store(root,s,meta,epoch,digest(regBytes),proposal,detail,reason,published)
 except Exception as exc:
  # No captured payload or exception text is copied to the controller log.
  print(s,'quality write unavailable',type(exc).__name__,flush=True)
def solver(root,s,regBytes,meta,raw,epoch):
 """One candidate slot per source, process lower priority; no auto control."""
 base=root/'calibration';p=base/f'{s}-independent-candidate.jpg';prior=base/f'{s}-independent-prior.json';out=base/f'{p.stem}-fixed-registration.json'
 q={};detail=None
 def reject(reason,**metrics):
  save_quality(root,s,meta,epoch,regBytes,q,detail,reason)
  return {'ok':False,'reason':reason,**metrics}
 try:
  atom(p,raw);atom(prior,regBytes)
  if out.exists():out.unlink()
  env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1'}
  env['HOUSEBOT_CAPTURE_FIXED_QUALITY']='1'
  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)|getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)
  proc=subprocess.run([sys.executable,str(Path(__file__).with_name('register_cameras_fixed.py')),str(prior),str(p)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=90,env=env,creationflags=creationflags)
  q=read(out)
  try:
   from registration_quality import unpack
   detail=unpack(proc.stdout,regBytes,q)
  except Exception as exc:
   print(s,'quality read unavailable',type(exc).__name__,flush=True)
  if proc.returncode or not q:return reject('no map solution',returncode=proc.returncode)
  if not good(q):return reject('independent map support insufficient',registeredPoints=q.get('registered_points'),heldout=q.get('heldout'),medianNativePx=q.get('median_reprojection_px'),p90NativePx=q.get('p90_reprojection_px'))
  return {'ok':True,'calibration':q,'meta':meta,'raw':raw,'regBytes':regBytes,'epoch':epoch,'_quality':detail}
 except (OSError,subprocess.TimeoutExpired,ValueError) as e:return reject(type(e).__name__)
 finally:
  for f in (p,prior,out):
   try:f.unlink()
   except OSError:pass
try:
 import registration_delta as _observer
except ImportError:
 _observer=None
class Runtime:
 def __init__(self,root):
  self.root=Path(root);self.base=self.root/'calibration';self.matcher=CameraMotion(self.base)
  self.pool=ThreadPoolExecutor(max_workers=1);self.pending=None;self.cache={};self.status={};self.last={};self.stableQueue=StableQueue();self.stableCancel=None
 def compare(self,a,b):return self.matcher.compare(a,b)
 def feature(self,b):return self.matcher.features(image(b))
 def publish(self):
  jsonatom(self.root/'camera-calibration-status.json',{'schema':1,'updatedAt':now(),'authority':'independent-camera-registration','poseInferenceRequired':False,'sources':self.status})
 def tick(self):
  self._pairs={}
  stable_candidate=None;headroom=stable_ready(read(self.root/'perception-health.json'),time.time());resource_ok=headroom and self.pending is None
  if not resource_ok:self.stableQueue.first.clear()
  active=set(sources(self.root))
  for s in list(self.status):
   if s not in active:self.status.pop(s,None)
  # Read all current sensor snapshots before doing slower per-camera alignment.
  # This is a single capture set, not a queue or retained video history.
  snapshots={s:fresh(self.root,s) for s in sorted(active)}
  for s in sorted(active):
   regPath=self.base/f'{s}-registration.json';r=read(regPath);ep,broad=selection(self.root,s,r)
   base={'source':s,'state':'unverified','validCameraGeometry':False,'validForPoseGeometry':False,'registrationGeneration':r.get('registeredAt'),'lensEpoch':ep.get('epoch'),'observedAt':None,'frameSha256':None,'reason':'no fresh reference alignment'}
   sample=snapshots.pop(s,None)
   if not sample:self.status[s]={**base,'state':'frame-unavailable'};continue
   meta,raw=sample;base.update({'observedAt':meta['observedAt'],'frameSha256':meta['sha256'],'frameWidth':meta.get('width'),'frameHeight':meta.get('height')})
   if ep.get('kind')!='registered-fixed-optics' and lens_motion_gate(ep,r,meta['observedAt']) is not None:self.status[s]={**base,'state':'lens-transition','reason':'current lens registration not verified'};continue
   if not established(r):self.status[s]={**base,'reason':'existing camera optics not validated'};continue
   if ep.get('kind')=='registered-fixed-optics' and (meta.get('width',0)*r['opticalModel']['height']!=meta.get('height',0)*r['opticalModel']['width']):
    self.status[s]={**base,'state':'calibrating','reason':'fixed optics frame dimensions changed','relocalizeRequested':True};continue
   try:
    regBytes=regPath.read_bytes()
    if json.loads(regBytes)!=r:continue
    regSha=digest(regBytes);base['registrationSha256']=regSha
    ck=self.cache.get(s)
    if not ck or ck['regSha']!=regSha:
     path=(self.base/r['keyframe']).resolve()
     if path.parent!=self.base.resolve():raise ValueError('invalid reference path')
     ck={'regSha':regSha,'ref':self.feature(path.read_bytes()),'lastSha':None,'lastFeat':None,'same':0,'mismatch':0,'recentStable':0,'result':None,'nextTry':0}
     self.cache[s]=ck
    if ck['lastSha']!=meta['sha256']:
     f=self.feature(raw);align=self.compare(ck['ref'],f);prior=self.compare(ck['lastFeat'],f) if ck['lastFeat'] is not None else {}
     # The immediately preceding comparison was prior -> current, if a prior exists.
     if _observer is not None:
      try:
       prev=ck.pop('_observed',None)
       current=_observer.marker(meta,ep,regSha)
       if prev and prev[1]==ck['lastSha'] and ck['lastFeat'] is not None:
        self._pairs[s]=(prev,current,ck['lastFeat'][0],f[0],prior,
                        getattr(self.matcher,'_last_supported_homography',None))
       ck['_observed']=current
      except Exception:
       ck.pop('_observed',None)
     ck['lastSha']=meta['sha256'];ck['lastFeat']=f;ck['result']=align
     stable=align.get('status')=='stable';ck['same']=ck['same']+1 if stable else 0
     ck['mismatch']=0 if stable else ck['mismatch']+1
     ck['recentStable']=ck['recentStable']+1 if prior.get('status')=='stable' else 0
    align=ck['result'] or {};base['alignment']=align
    if ck['same']>=2:
     try:frame_sha=digest((self.base/'reference-display-transform.json').read_bytes())
     except OSError:frame_sha=None
     if (ck.get('cameraTransform') or {}).get('referenceDisplayTransformSha256')!=frame_sha or not ck.get('cameraTransform'):
      ck['cameraTransform']=accepted_transform(self.root,s,regBytes)
     base['cameraTransform']=observation_transform(ck.get('cameraTransform'),meta)
     self.status[s]={**base,'state':'registered','validCameraGeometry':True,'reason':'two distinct fresh background frames aligned to accepted calibrated reference','calibration':{'heldout':r.get('heldout'),'p90NativePx':r.get('p90_reprojection_px'),'position_display':r.get('position_display'),'R_world_to_camera':r.get('R_world_to_camera')}}
     try:
      slot=publish_qualified_frame(self.root,s,meta,raw,self.status[s])
      if slot:self.status[s]['qualifiedFrame']=slot
     except OSError:pass # Existing exact-current source remains available.
     if resource_ok and stable_candidate is None and ck['same']>=2 and ck['recentStable']>=1 and self.pending is None:
      pair=self.stableQueue.observe(s,meta,raw,regBytes,self.status[s],time.time(),time.monotonic())
      if pair is not None:stable_candidate=(s,regBytes,pair,dict(self.status[s]))
    elif self.pending and self.pending[0]==s and self.pending[2]=='relocalize':
     self.status[s]={**base,'state':'calibrating','reason':'independent held-out map registration running'}
    else:
     moved=align.get('status')=='moved' or ck['mismatch']>=2
     self.status[s]={**base,'state':'calibrating' if moved else 'unverified','reason':'background no longer matches old calibrated mount' if moved else 'awaiting distinct stable reference evidence','relocalizeRequested':bool(moved)}
     if moved and broad and ck['mismatch']>=2 and ck['recentStable']>=1 and len(ck['lastFeat'][1])>=65 and self.pending is None and time.monotonic()>=ck['nextTry']:
      self.pending=(s,self.pool.submit(solver,self.root,s,regBytes,meta,raw,ep),'relocalize');self.status[s]['reason']='independent held-out map registration started';self.publish()
   except (OSError,ValueError,TypeError,cv2.error,KeyError) as e:self.status[s]={**base,'reason':'reference evidence unavailable: '+type(e).__name__}
  # Existing relocalization always has first claim to the one matcher executor. Stable work never changes camera validity.
  for s in list(self.stableQueue.first):
   if s not in active or self.status.get(s,{}).get('validCameraGeometry') is not True:self.stableQueue.first.pop(s,None)
  if self.pending and self.pending[2]=='stable-refinement' and (not headroom or any(x.get('relocalizeRequested') for x in self.status.values()) or self.status.get(self.pending[0],{}).get('validCameraGeometry') is not True):
   if self.stableCancel is not None:self.stableCancel.set()
  if self.pending is None and resource_ok and stable_candidate is not None:
   s,regBytes,pair,status=stable_candidate;self.stableQueue.start(s,time.monotonic());self.stableCancel=threading.Event();self.pending=(s,self.pool.submit(stable_match_pair,self.base,s,regBytes,pair,status,Path(__file__).with_name('register_cameras_fixed.py'),self.stableCancel),'stable-refinement')
  if self.pending and self.pending[1].done() and self.pending[2]=='stable-refinement':
   s,f,_=self.pending;self.pending=None;self.stableQueue.finish(s);was_cancelled=self.stableCancel is not None and self.stableCancel.is_set();self.stableCancel=None
   try:
    q=f.result();current=self.status.get(s,{});cas=q.get('authorityCAS',{});path=self.base/f'{s}-registration.json'
    if not was_cancelled and q.get('consumePair') and current.get('validCameraGeometry') is True and current.get('registrationSha256')==cas.get('registrationSha256')==digest(path.read_bytes()) and current.get('registrationGeneration')==cas.get('registrationGeneration') and current.get('lensEpoch')==cas.get('lensEpoch') and current.get('alignment',{}).get('status')=='stable':
     # Candidate-only checkpoint; no publish, no calibration/lens/state-generation mutation. Retain just latest numeric receipt.
     folder=self.base/'correspondence-quality'/f'source-{s}';folder.mkdir(parents=True,exist_ok=True);jsonatom(folder/'stable-refinement-candidate.json',q)
   except (OSError,ValueError,TypeError,KeyError,subprocess.TimeoutExpired):pass
  if self.pending and self.pending[1].done() and self.pending[2]=='relocalize':
   s,f,_=self.pending;self.pending=None;q=f.result()
   if s in self.cache:self.cache[s]['nextTry']=time.monotonic()+30
   if q.get('ok'):
    try:self.promote(s,q)
    except (OSError,ValueError,TypeError,cv2.error,KeyError) as e:
     self.status[s]={**self.status.get(s,{}),'state':'calibrating','validCameraGeometry':False,'reason':'candidate no longer current: '+str(e)[:180]}
     known=('registration changed','lens changed','no independent fresh frame','distinct fresh witness unavailable','fresh view no longer aligned with candidate','registration/lens changed concurrently','concurrent authority change')
     reason=str(e) if str(e) in known else 'promotion error: '+type(e).__name__
     save_quality(self.root,s,q['meta'],q['epoch'],q['regBytes'],q['calibration'],q.get('_quality'),reason)
    else:
     save_quality(self.root,s,q['meta'],q['epoch'],q['regBytes'],q['calibration'],q.get('_quality'),'promoted-awaiting-background-acknowledgement',True)
   else:
    self.status[s]={**self.status.get(s,{}),'state':'calibrating','validCameraGeometry':False,'reason':q['reason'],'candidateQuality':{k:v for k,v in q.items() if k not in ('ok','reason')}}
   print(s,'candidate',self.status.get(s,{}).get('reason'),flush=True)
  self.publish()
 def promote(self,s,q):
  path=self.base/f'{s}-registration.json'
  if path.read_bytes()!=q['regBytes']:raise ValueError('registration changed')
  old=json.loads(q['regBytes']);ep,broad=selection(self.root,s,old)
  if not broad or ep!=q['epoch']:raise ValueError('lens changed')
  current=fresh(self.root,s)
  if not current:raise ValueError('no independent fresh frame')
  m,raw=current
  if m['sha256']==q['meta']['sha256']:raise ValueError('distinct fresh witness unavailable')
  witness=self.compare(self.feature(q['raw']),self.feature(raw))
  if witness.get('status')!='stable' or witness.get('coverageCells',0)<5:raise ValueError('fresh view no longer aligned with candidate')
  if path.read_bytes()!=q['regBytes'] or read(self.root/f'camera-lens-epoch-{s}.json')!=ep:raise ValueError('registration/lens changed concurrently')
  # Physical mount change means old alternate cache cannot be inherited. Keep only
  # two dedicated latest reference slots; previous production references preserved.
  a=f'{s}-independent-reference-0.jpg';b=f'{s}-independent-reference-1.jpg';key=b if old.get('keyframe')==a else a
  newAt=now();cal=dict(q['calibration']);cal.update({'registeredAt':newAt,'keyframe':key})
  cal['lensCalibration']={'validated':True,'epoch':ep['epoch'],'requestedMode':3,'reportedMode':3,'mountRevision':newAt,'anchorKeyframe':key,
      'opticalSignature':{'scale':1.0},'alternateCacheCompatible':False,'priorCacheMountRevision':(old.get('lensCalibration') or {}).get('mountRevision'),
      'activationEvidence':{'source':s,'epoch':ep['epoch'],'frameSha256':q['meta']['sha256'],'frameObservedAt':q['meta']['observedAt'],
        'independentFreshFrameSha256':m['sha256'],'independentFreshFrameAt':m['observedAt'],'sameViewAlignment':witness,'method':'raw-only fixed broad PnP with withheld map landmarks and distinct current same-view witness; prior alternate cache not validated'}}
  atom(self.base/key,q['raw'])
  if path.read_bytes()!=q['regBytes'] or read(self.root/f'camera-lens-epoch-{s}.json')!=ep:raise ValueError('concurrent authority change')
  # Preserve the exact previous numeric registration as one replaceable rollback receipt.
  atom(self.base/f'{s}-independent-prior-registration.json',q['regBytes'])
  jsonatom(path,cal);self.cache.pop(s,None)
  self.status[s]={**self.status.get(s,{}),'state':'calibrating','validCameraGeometry':False,'registrationGeneration':newAt,'registrationSha256':digest(path.read_bytes()),'lensEpoch':ep['epoch'],'reason':'new independently held-out camera pose; awaiting two current background receipts','calibration':{'heldout':cal['heldout'],'registeredPoints':cal['registered_points'],'medianNativePx':cal['median_reprojection_px'],'p90NativePx':cal['p90_reprojection_px'],'position_display':cal['position_display'],'R_world_to_camera':cal['R_world_to_camera']}}
def main():
 import argparse,msvcrt
 p=argparse.ArgumentParser();p.add_argument('--state',type=Path,default=STATE);a=p.parse_args()
 lock=open(a.state/'camera-calibration-runtime.lock','a+b')
 lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
 try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
 except OSError:raise SystemExit('independent camera calibration already running')
 r=Runtime(a.state);print('independent camera calibration running',flush=True)
 while True:
  try:r.tick()
  except Exception as e:
   r._pairs={}
   print('calibration tick',type(e).__name__,flush=True)
  # Authority has already published. Use the existing pause, never wait for
  # observer retries, and release the previous grayscale reference before sleep.
  deadline=time.monotonic()+1.0
  try:
   if _observer is not None and r._pairs:_observer.publish(r.root,r._pairs,r.status)
  except Exception as e:print('numeric comparison unavailable',type(e).__name__,flush=True)
  finally:r._pairs={}
  time.sleep(max(0.0,deadline-time.monotonic()))
if __name__=='__main__':main()
