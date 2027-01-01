"""Optional stable-view matching jobs, using existing calibrated snapshot and same matcher/pool.
No real capture, geometry writes, model inference, or extra workers. Caller owns runtime main thread.
"""
import datetime as dt,hashlib,json,os,sys,subprocess,tempfile,time
from pathlib import Path
import numpy as np
from registration_quality import unpack,encode,sha
from refinement_receipt_gate import evaluate_pair

def stamp(v):
 try:return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
 except (TypeError,AttributeError,ValueError):return None

def ready(health,wall):
 t=stamp(health.get('at'));ram=health.get('ram',{});cpu=health.get('cpu',{})
 return t is not None and 0<=wall-t<=5 and cpu.get('utilizationPct',100)<80 and ram.get('availableMiB',0)>=2600

def cancellable_matcher(args,env,flags,cancel,timeout=60):
 """Cancel only this newly spawned feature-only matcher, never a normal relocalizer."""
 if cancel.is_set():return None
 with subprocess.Popen(args,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,creationflags=flags) as p:
  deadline=time.monotonic()+timeout
  while True:
   if cancel.is_set() or time.monotonic()>=deadline:
    p.terminate()
    try:p.communicate(timeout=2)
    except subprocess.TimeoutExpired:p.kill();p.communicate()
    return None
   try:
    out,err=p.communicate(timeout=.20)
    return (p.returncode,out)
   except subprocess.TimeoutExpired:continue

def match_pair(base,source,registration_bytes,pair,status,solver_path,cancel):
 """One lower-priority matcher subprocess, mandatory existing read-only descriptor bank."""
 tr_path=base/'reference-display-transform.json';index=base/'map-descriptors-normal-light-v1.npz';tr=tr_path.read_bytes();before=(index.stat().st_size,index.stat().st_mtime_ns);rh=sha(registration_bytes);reg=json.loads(registration_bytes);lens=reg['lensCalibration']['epoch'];metas=[]
 with tempfile.TemporaryDirectory(prefix='stable-refinement-',dir=base) as tmp:
  folder=Path(tmp);prior=folder/'prior.json';prior.write_bytes(registration_bytes);frames=[]
  for i,(meta,raw) in enumerate(pair):
   if sha(raw)!=meta['sha256'] or meta.get('source')!=source:raise ValueError('exact existing snapshot mismatch')
   f=folder/f'frame-{i}.jpg';f.write_bytes(raw);frames.append(f);metas.append(meta)
  env={**os.environ,'HOUSEBOT_CAPTURE_FIXED_QUALITY':'1','HOUSEBOT_STABLE_FEATURE_ONLY':'1','HOUSEBOT_STABLE_FEATURE_BASE':str(base),'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1'}
  flags=getattr(subprocess,'CREATE_NO_WINDOW',0)|getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)
  out=cancellable_matcher([sys.executable,str(solver_path),str(prior),*map(str,frames)],env,flags,cancel)
  if out is None:return {'decision':'defer-preempted-or-timeout'}
  if out[0]!=0:return {'decision':'defer-matcher-unavailable'}
  lines=[s for s in out[1].splitlines() if s.startswith('housebot-quality-v1 ')]
  if len(lines)!=2:return {'decision':'defer-incomplete-matcher-receipts'}
  details=[unpack(s,registration_bytes,None) for s in lines]
 if cancel.is_set():return {'decision':'defer-preempted'}
 if (index.stat().st_size,index.stat().st_mtime_ns)!=before or tr_path.read_bytes()!=tr:return {'decision':'defer-map-changed'}
 with np.load(index) as data:
  ids=data['ids'];xyz=data['xyz'];h=hashlib.sha256()
  for arr in (ids,xyz):h.update(encode([str(arr.dtype),arr.shape]));h.update(memoryview(np.ascontiguousarray(arr)).cast('B'))
  sha_index=h.hexdigest();needed={int(row[0]) for q in details for row in q['points']};mask=np.isin(ids,list(needed));selected_ids=ids[mask];selected_xyz=xyz[mask];points={int(i):x.tolist() for i,x in zip(selected_ids,selected_xyz)}
  # Duplicated map descriptors may refer to the same point; reject inconsistent coordinates before evaluation.
  if any(int(i) in points and not np.array_equal(x,points[int(i)]) for i,x in zip(selected_ids,selected_xyz)):return {'decision':'defer-inconsistent-index-landmark'}
 if cancel.is_set():return {'decision':'defer-preempted'}
 receipts=[{'source':source,'frameSha256':m['sha256'],'frameObservedAt':m['observedAt'],'priorRegistrationSha256':rh,'lensEpoch':lens,'quality':q} for m,q in zip(metas,details)]
 return evaluate_pair(source=source,registration_bytes=registration_bytes,transform_bytes=tr,landmark_index_sha256=sha_index,xyz_by_id=points,fit_receipt=receipts[0],heldout_receipt=receipts[1],current_status=status,consumed_pairs=set(),now_s=time.time())

class StableQueue:
 def __init__(self,interval_s=300,min_pair_gap_s=1):self.interval=interval_s;self.gap=min_pair_gap_s;self.first={};self.next={};self.active=None
 def observe(self,source,meta,raw,reg_bytes,status,wall,mono):
  if status.get('validCameraGeometry') is not True or status.get('registrationSha256')!=sha(reg_bytes) or status.get('frameSha256')!=meta.get('sha256') or status.get('alignment',{}).get('status')!='stable':self.first.pop(source,None);return None
  if self.active is not None or mono<self.next.get(source,0):return None
  t=stamp(meta.get('observedAt'))
  if t is None or not 0<=wall-t<=2.5 or sha(raw)!=meta.get('sha256'):return None
  old=self.first.get(source)
  if old is None and self.first:return None
  if old is None or old[0]!=sha(reg_bytes) or wall-old[1]>2.5+self.gap:
   self.first[source]=(sha(reg_bytes),t,meta,raw);return None
  if meta['sha256']==old[2]['sha256'] or t-old[1]<self.gap:return None
  self.first.pop(source,None);return ((old[2],old[3]),(meta,raw))
 def start(self,source,mono):self.active=source;self.next[source]=mono+self.interval;self.first.clear()
 def finish(self,source):
  if self.active==source:self.active=None
