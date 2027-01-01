"""Explicit sequential calibrated lens sweep; never both cameras concurrently.
No raw media files; numeric receipts and validated lens transforms only.
"""
import argparse,sys,time,json,datetime as dt,hashlib,uuid,os,threading
from pathlib import Path
from trial_epoch import STATE,ROOT,stamp,log,state,read_frame,quality,mode_name,status,DirectGoPro
from lens_warp import match_images
from fit_lens import fit
from fit_lens_brown import fit as fit_brown

def state(p):
 for _ in range(8):
  try:
   q=json.loads(p.read_text(encoding='utf-8-sig'))
   if isinstance(q,dict):return q
  except (OSError,ValueError):pass
  time.sleep(.045)
 raise RuntimeError('atomic state unavailable')

def atomic(p,doc):
 q=p.with_suffix('.'+str(os.getpid())+'-'+uuid.uuid4().hex+'.tmp');q.write_text(json.dumps(doc,separators=(',',':'),allow_nan=False),encoding='utf-8')
 for _ in range(60):
  try:os.replace(q,p);return
  except PermissionError:time.sleep(.06)
 raise RuntimeError('atomic replace blocked')
class Sweep:
 def __init__(self,source):
  self.source=source;self.peer='kitchen' if source=='living' else 'living';self.port=8555 if source=='living' else 8554;self.peer_stale_since=None;self.require_peer=True;self.marker=STATE/('camera-lens-epoch-'+source+'.json');self.maintenance=STATE/('camera-recovery-'+source+'-maintenance.json');self.c=DirectGoPro(STATE/'gopro-cohn'/(source+'.json'))
 def peer_ok(self):
  if not self.require_peer:return
  try:p=state(STATE/'perception-health.json')['sources'][self.peer]
  except (RuntimeError,KeyError):return
  now=time.monotonic()
  p=p if isinstance(p,dict) else {};ageMs=p.get('feedAgeMs');numeric=isinstance(ageMs,(int,float)) and not isinstance(ageMs,bool)
  if p.get('feedFresh') and numeric and ageMs<2500:self.peer_stale_since=None;return
  if self.peer_stale_since is None:self.peer_stale_since=now
  if now-self.peer_stale_since>5 or (numeric and ageMs>8000):raise RuntimeError('peer persistently stale')
 def collect(self,after,count=3):
  results=[];seen=set();deadline=time.monotonic()+9
  while len(results)<count and time.monotonic()<deadline:
   self.peer_ok();r=read_frame(self.source,after)
   if r and r[1] not in seen:seen.add(r[1]);results.append(r)
   time.sleep(.14)
  if len(results)<count:raise RuntimeError('fresh frame count insufficient')
  if count>=2:
   q=quality(results[0][2],results[-1][2])
   if q['inliers']<30 or q['scale'] is None or not .9<q['scale']<1.1:raise RuntimeError('incoherent actual frames')
  return results
 def transition(self,m):
  d={'schema':1,'source':self.source,'epoch':uuid.uuid4().hex,'phase':'transitioning','requestedMode':m,'requestedName':mode_name(m),'readbackMode':None,'readbackName':None,'startedAt':stamp(),'firstFreshFrameAt':None,'firstFreshFrameSha':None};atomic(self.marker,d);return d
 def change(self,m,cache=None):
  self.peer_ok();epoch=self.transition(m);t=time.monotonic();start=time.time();st=self.c.get('/gopro/webcam/stop');ans=self.c.get('/gopro/webcam/start',{'res':12,'fov':m,'port':self.port,'protocol':'TS'});actual=status(self.c)
  for _ in range(16):
   if actual[1:]==(1,2):break
   time.sleep(.35);actual=status(self.c)
  log('lens-command',source=self.source,requestedMode=m,readbackMode=actual[0],response=ans,stop=st,controlMs=round((time.monotonic()-t)*1000))
  if actual[1:]!=(1,2) or actual[0] not in (0,2,3,4):raise RuntimeError('actual lens/preview unverified')
  if cache:
   # No fixed two-second wait for known mode: actual fresh optical signature is
   # the gate, with three coherent new frames and exact readback.
   entry=cache['entries'][str(m)];expected=float(entry['opticalSignature']['scale']);anchor=(STATE/'calibration'/cache['anchorLegacy']['keyframe']).read_bytes();assert hashlib.sha256(anchor).hexdigest()==cache['anchorImageSha256'];frames=[];seen=set();deadline=time.monotonic()+9
   while len(frames)<3 and time.monotonic()<deadline:
    self.peer_ok();r=read_frame(self.source,start)
    if r and r[1] not in seen:
     seen.add(r[1]);q=quality(anchor,r[2]);scale=q.get('scale')
     if q.get('inliers',0)>=30 and scale is not None and abs(scale/expected-1)<.035:frames.append(r)
     else:frames.clear()
    time.sleep(.08)
   if len(frames)<3:raise RuntimeError('known optical signature not verified')
  else:frames=self.collect(time.time()+2)
  assert status(self.c)==actual,'lens changed before sampling';epoch.update(phase='settled',readbackMode=actual[0],readbackName=mode_name(actual[0]),settledAt=stamp(),firstFreshFrameAt=dt.datetime.fromtimestamp(frames[0][0],dt.timezone.utc).isoformat(),firstFreshFrameSha=frames[0][1]);atomic(self.marker,epoch);log('lens-settled',source=self.source,requestedMode=m,readbackMode=actual[0],firstFreshMs=round((frames[0][0]-start)*1000),epoch=epoch['epoch']);return actual[0],frames,epoch
 def hot_change(self,m,cache):
  # Verified hot FOV legacy path, with distinct synchronous intent and actual optical
  # transition. Preserve old geometry only through independently verified old frames.
  entry=cache['entries'][str(m)];expected=int(entry['reportedMode']);newScale=float(entry['opticalSignature']['scale']);anchor=(STATE/'calibration'/cache['anchorLegacy']['keyframe']).read_bytes()
  if hashlib.sha256(anchor).hexdigest()!=cache['anchorImageSha256']:raise RuntimeError('cache anchor hash mismatch')
  self.peer_ok();previous=state(self.marker);prevReg=state(STATE/'calibration'/(self.source+'-registration.json'));oldMode=previous.get('requestedMode');oldEntry=cache['entries'].get(str(oldMode),{});oldScale=float((oldEntry.get('opticalSignature') or {}).get('scale',1.));
  gap=abs(newScale/oldScale-1);tol=max(.016,min(.065,gap*.32));
  def classify(r):
   q=quality(anchor,r[2]);v=q.get('scale')
   if v is None or q['inliers']<30:return 'ambiguous'
   eo=abs(v/oldScale-1);en=abs(v/newScale-1)
   if gap>.035 and eo<tol and eo<en:return 'old'
   if en<tol and en<eo:return 'new'
   return 'ambiguous'
  r0=read_frame(self.source,0);gate=STATE/'calibration'/'lens-commanding-ui-ready.json';enabled=False
  try:enabled=state(gate).get('ready') is True
  except RuntimeError:pass
  oldVerified=bool(enabled and previous.get('phase')=='settled' and oldMode is not None and r0 and 0<=time.time()-r0[0]<=.70 and classify(r0)=='old')
  epoch={'schema':1,'source':self.source,'epoch':uuid.uuid4().hex,'phase':'commanding' if oldVerified else 'transitioning','requestedMode':m,'requestedName':mode_name(m),'readbackMode':None,'readbackName':None,'startedAt':stamp(),'previousEpoch':previous.get('epoch'),'previousRequestedMode':oldMode,'previousReportedMode':previous.get('readbackMode'),'previousRegistrationGeneration':prevReg.get('registeredAt'),'lastVerifiedOldFrameAt':dt.datetime.fromtimestamp(r0[0],dt.timezone.utc).isoformat() if oldVerified else None,'lastVerifiedOldFrameSha':r0[1] if oldVerified else None,'firstFreshFrameAt':None,'firstFreshFrameSha':None}
  atomic(self.marker,epoch);started=time.time();log('lens-command-intent',source=self.source,requestedMode=m,previousMode=oldMode,phase=epoch['phase'],epoch=epoch['epoch'])
  done=threading.Event();lock=threading.Lock();seen=set();good=[];lastOld=[r0[0] if oldVerified else None];fail=[]
  def watch():
   try:
    deadline=time.monotonic()+12
    while not done.wait(.06) and time.monotonic()<deadline:
     r=read_frame(self.source,started-.1)
     if not r or r[1] in seen:continue
     seen.add(r[1]);kind=classify(r);at=dt.datetime.fromtimestamp(r[0],dt.timezone.utc).isoformat()
     with lock:
      if kind=='old':
       lastOld[0]=r[0];good.clear()
       if epoch['phase']=='commanding':epoch.update(lastVerifiedOldFrameAt=at,lastVerifiedOldFrameSha=r[1]);atomic(self.marker,epoch)
      else:
       if epoch['phase']=='commanding':epoch.update(phase='transitioning',actualTransitionAt=at);atomic(self.marker,epoch);log('actual-optical-transition',source=self.source,epoch=epoch['epoch'],classification=kind,observedAt=at)
       if kind=='new':good.append(r)
       else:good.clear()
     if len(good)>=3:return
   except Exception as e:fail.append(type(e).__name__)
  th=threading.Thread(target=watch,daemon=True);th.start()
  try:
   ans=self.c.get('/gp/gpWebcam/SETTINGS',{'fov':m});deadline=time.monotonic()+9
   while time.monotonic()<deadline and len(good)<3 and not fail:self.peer_ok();time.sleep(.1)
   done.set();th.join(2);actual=status(self.c)
   if fail or len(good)<3 or actual!=(expected,1,2):
    log('hot-lens-verification-failed',source=self.source,requestedMode=m,reportedMode=actual[0],previousMode=oldMode,preview=actual[1],webcamState=actual[2],verifiedNewFrames=len(good),distinctFrames=len(seen),lastOldMs=round((lastOld[0]-started)*1000) if lastOld[0] is not None else None,elapsedMs=round((time.time()-started)*1000),verifierError=fail[0] if fail else None)
    raise RuntimeError('hot command lacks verified coherent new optics')
   epoch.update(phase='settled',readbackMode=actual[0],readbackName=mode_name(actual[0]),settledAt=stamp(),firstFreshFrameAt=dt.datetime.fromtimestamp(good[0][0],dt.timezone.utc).isoformat(),firstFreshFrameSha=good[0][1]);atomic(self.marker,epoch);log('hot-lens-settled',source=self.source,requestedMode=m,reportedMode=actual[0],firstFreshMs=round((good[0][0]-started)*1000),lastOldMs=round((lastOld[0]-started)*1000) if lastOld[0] is not None else None,epoch=epoch['epoch']);return actual[0],good,epoch
  finally:done.set();th.join(2)
 def run(self,dwell):
  self.peer_ok();guard=state(STATE/'camera-registration-validity.json')['sources'][self.source];assert guard['validForWorldGeometry'] and guard['motionStatus']=='stable' and guard['stableObservations']>=35,'source not stable long enough';anchor=state(STATE/'calibration'/(self.source+'-registration.json'));assert status(self.c)==(3,1,2),'broad baseline not ready';assert not self.maintenance.exists(),'unexpected maintenance marker';atomic(self.maintenance,{'source':self.source,'state':'paused-for-lens-calibration','at':stamp()})
  frames={};receipt={'schema':1,'source':self.source,'mountRevision':anchor['registeredAt'],'startedAt':stamp(),'modes':{},'restored':False}
  try:
   frames[3]=self.collect(time.time()-.2);log('baseline',source=self.source,frames=len(frames[3]))
   for m in (0,4,2):
    a,rs,e=self.change(m);frames[m]=rs;alignment=quality(frames[3][0][2],rs[0][2]);receipt['modes'][str(m)]={'requestedMode':m,'reportedMode':a,'epoch':e['epoch'],'frameTimestamps':[z[0] for z in rs],'frameShas':[z[1] for z in rs],'opticalSignature':alignment};log('optical-signature',source=self.source,requestedMode=m,reportedMode=a,**alignment);time.sleep(dwell)
  except Exception as e:receipt['error']=type(e).__name__;log('sweep-error',source=self.source,error=type(e).__name__,httpCode=getattr(e,'code',None))
  finally:
   try:
    self.require_peer=False;a,rs,e=self.change(3);receipt['restored']=a==3;assert receipt['restored'];receipt['restoredAlignment']=quality(frames[3][0][2],rs[0][2]) if 3 in frames else None;log('broad-restored',source=self.source,verified=True,alignment=receipt['restoredAlignment']);self.maintenance.unlink(missing_ok=True)
   except Exception as e:receipt['restoreError']=type(e).__name__;log('restore-error',source=self.source,error=type(e).__name__)
  # Numeric calibration after restoring broad. Use first coherent paired sample and independent heldout matches.
  for m,rs in frames.items():
   try:
    row=receipt['modes'].setdefault(str(m),{'requestedMode':m,'reportedMode':m});q=match_images(rs[0][2],frames[3][0][2],anchor);row['crossLens']=q;log('warp-calibration',source=self.source,requestedMode=m,reportedMode=row['reportedMode'],valid=q.get('valid'),pairs=q.get('pairs'),heldout=q.get('heldout'),forward=q.get('forwardNativePx'),inverse=q.get('inverseNativePx'),roundtrip=q.get('roundtripGridNativePx'),reason=q.get('reason'))
    if m!=3:
     angular=fit([z[2] for z in rs],anchor,mode_name(m));row['angularIndependentMap']=angular;log('map-calibration',source=self.source,requestedMode=m,valid=angular.get('valid'),heldout=angular.get('heldout'),medianPx=angular.get('median_reprojection_px'),p90Px=angular.get('p90_reprojection_px'))
   except Exception as e:log('fit-error',source=self.source,requestedMode=m,error=type(e).__name__)
  frames.clear();receipt['completedAt']=stamp();p=Path(__file__).with_name(self.source+'-lens-sweep-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json');atomic(p,receipt);print('receipt',p.name,flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--source',choices=['living','kitchen'],required=True);p.add_argument('--dwell',type=float,default=2);a=p.parse_args();assert 0<=a.dwell<=15;Sweep(a.source).run(a.dwell)







