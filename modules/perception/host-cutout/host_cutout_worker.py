"""Call-scoped native camera -> selected opaque host cutout, latest-only.
The parent owns call admission and registered local camera endpoints.
Stdout carries only processed JPEG frames; no raw images leave this worker.
"""
import argparse,base64,json,threading,time,uuid,subprocess,sys,re,os,queue,hashlib,datetime as dt
from urllib.parse import urlsplit
from http.client import HTTPConnection
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np,cv2
from host_cutout_compositor import Candidate,Director,bounds,select_person,inspect

class LatestReader:
 def __init__(self,source,url,ffmpeg,width=960,height=540,gpu=False):
  u=urlsplit(url)
  if u.scheme!='rtsp' or u.hostname not in ('127.0.0.1','localhost') or u.username or u.password or u.fragment or u.query or not u.port or not re.fullmatch(r'/[A-Za-z0-9_-]{1,120}',u.path):raise ValueError('Expected registered local RTSP source')
  self.source=source;self.url=url;self.w=width;self.h=height;self.ffmpeg=ffmpeg;self.gpu=gpu;self.last=None;self.done=threading.Event();self.proc=None;self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
 def run(self):
  while not self.done.is_set():
   epoch=uuid.uuid4().hex;seq=0;size=self.w*self.h*3
   try:
    base=[self.ffmpeg,'-nostdin','-hide_banner','-loglevel','error','-rtsp_transport','tcp','-threads','2']
    vf=f'scale={self.w}:{self.h}:force_original_aspect_ratio=decrease,pad={self.w}:{self.h}:(ow-iw)/2:(oh-ih)/2'
    if self.gpu:
     base+=['-hwaccel','cuda','-hwaccel_output_format','cuda'];vf=f'scale_cuda={self.w}:{self.h}:force_original_aspect_ratio=decrease:force_divisible_by=2:format=nv12,hwdownload,format=nv12,pad={self.w}:{self.h}:(ow-iw)/2:(oh-ih)/2'
    self.proc=subprocess.Popen(base+['-i',self.url,'-an','-vf',vf,'-pix_fmt','bgr24','-f','rawvideo','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    while not self.done.is_set():
     data=self.proc.stdout.read(size)
     if len(data)!=size:break
     seq+=1;self.last=(epoch,seq,time.monotonic(),np.frombuffer(data,np.uint8).reshape(self.h,self.w,3))
   except OSError:pass
   finally:
    self.last=None
    if seq==0:self.gpu=False
    if self.proc is not None and self.proc.poll() is None:self.proc.terminate()
   self.done.wait(.35)
 def close(self):
  self.done.set()
  if self.proc is not None and self.proc.poll() is None:self.proc.terminate()
  self.thread.join(timeout=2)

class MaskModel:
 def __init__(self,model,device,imgsz,face_model=None):
  import torch
  from libreyolo import LibreYOLO
  torch.set_num_threads(2);cv2.setNumThreads(1)
  if device.startswith('cuda') and torch.cuda.is_available():torch.cuda.set_per_process_memory_fraction(.15,0)
  self.model=LibreYOLO(model);self.device=device;self.imgsz=imgsz;self.previous={};self.last_stats={};self.reacquire={};self.faces=cv2.CascadeClassifier(str(Path(cv2.data.haarcascades)/'haarcascade_frontalface_default.xml'));self.yunet=cv2.FaceDetectorYN_create(face_model,"",(160,160),.68,.3,64) if face_model else None
 def warm(self):self.model(np.zeros((540,960,3),np.uint8),device=self.device,classes=[0],max_det=10,imgsz=self.imgsz,save=False)
 def infer(self,source,sample,mode,refresh=None):
  epoch,seq,at,im=sample;h,w=im.shape[:2]
  prior=self.previous.get(source);prior=prior if prior and prior[2]==epoch else None;previous=prior[1] if prior and 0<=at-prior[0]<=1.5 else None
  def predict(frame):
   r=self.model(frame,device=self.device,classes=[0],max_det=10,conf=.25,imgsz=self.imgsz,save=False)
   if isinstance(r,list):r=r[0]
   if not len(r.boxes) or r.masks is None:return None,None
   raw=r.masks.data;return r,raw.detach().cpu().numpy() if hasattr(raw,'detach') else raw
  r,raw=predict(im);self.last_stats={'detections':0 if r is None else len(r.boxes),'result':'no-person','reacquire':False,'consumed':(epoch,seq)}
  index,box=select_person(raw,previous) if raw is not None else (None,None)
  if raw is not None and index is None:self.last_stats['result']='ambiguous-person';return None
  if raw is None:
   # A fixed wide shot can make a clearly visible person too small in the
   # model input. On a miss, alternate a magnified search region over subsequent
   # frames, preferring the last measured location. Still require a fresh,
   # real segmentation at the same confidence, not a propagated or invented mask.
   # Follow the existing latest-only source policy between the two serialized
   # model passes. Do not spend a second inference on an already aging raster.
   newer=refresh() if refresh is not None else None
   if newer is not None and newer[0]==epoch and newer[1]>seq and newer[2]>=at and newer[3].shape==im.shape:
    epoch,seq,at,im=newer;self.last_stats['consumed']=(epoch,seq)
    previous=prior[1] if prior and 0<=at-prior[0]<=1.5 else None
   n=self.reacquire.get(source,0);self.reacquire[source]=n+1
   if prior and at-prior[0]<=5 and n%3!=2:
    b=prior[1]*np.array([w,h,w,h]);cx=(b[0]+b[2])/2
    width=min(w,max(w*.45,(b[2]-b[0])*2.4));x0=max(0,min(w-width,cx-width/2));x1=x0+width
   else:
    width=w*.64;x0=(w-width)*(.0,.5,1.)[n%3];x1=x0+width
   x0,x1=int(x0),int(x1)
   if x1-x0>=w-5:return None
   rr,crops=predict(im[:,x0:x1])
   if crops is None:return None
   # Crop masks mapped back into the source coordinate system.
   full=[]
   for cm in crops:
    cm=cv2.resize(cm,(x1-x0,h),interpolation=cv2.INTER_LINEAR) if cm.shape!=(h,x1-x0) else cm
    bb=bounds(cm>=.5)
    if bb is None or (x0>0 and bb[0]<=2) or (x1<w and bb[2]>=x1-x0-2):full.append(np.zeros((h,w),np.float32));continue
    fm=np.zeros((h,w),np.float32);fm[:,x0:x1]=cm;full.append(fm)
   valid=[i for i,m in enumerate(full) if np.any(m>=.5)]
   if not valid:return None
   choice,box=select_person(np.asarray([full[i] for i in valid]),previous)
   if choice is None:self.last_stats['result']='ambiguous-person';return None
   index=valid[choice];raw=full;r=rr;self.last_stats['reacquire']=True
  self.previous[source]=(at,box,epoch);self.last_stats['result']='selected';m=raw[index]
  if m.shape!=im.shape[:2]:m=cv2.resize(m,(w,h),interpolation=cv2.INTER_LINEAR)
  face,front=self.measure_face(im,m)
  if mode=='face' and face is None:self.last_stats['result']='no-face';return None
  self.last_stats['frontScore']=front
  return Candidate(source,epoch,seq,at,im,m,float(r.boxes.conf[index]),face,front)
 def measure_face(self,im,mask):
  # Only head-region landmarks on the current segmented person; no identity
  # recognition, no template, and no image or landmark retention.
  b=bounds(mask>=.5)
  if b is None:return None,0.
  x,y,X,Y=map(int,b);Y=min(Y,y+max(24,round((Y-y)*.48)));roi=im[y:Y,x:X]
  if min(roi.shape[:2])<12:return None,0.
  ratio=min(3.,192/max(roi.shape[:2]));w=max(12,round(roi.shape[1]*ratio));h=max(12,round(roi.shape[0]*ratio));img=cv2.resize(roi,(w,h));sx=roi.shape[1]/w;sy=roi.shape[0]/h
  if self.yunet is not None:
   self.yunet.setInputSize((w,h));_,det=self.yunet.detect(img);candidates=[]
   for row in ([] if det is None else det):
    a,b,c,d=map(float,row[:4]);box=(x+a*sx,y+b*sy,x+(a+c)*sx,y+(b+d)*sy);xx,yy,XX,YY=map(int,box)
    if xx<0 or yy<0 or XX>im.shape[1] or YY>im.shape[0] or XX<=xx or YY<=yy:continue
    if (mask[yy:YY,xx:XX]>=.5).mean()<.5:continue
    right,left,nose=row[4:6],row[6:8],row[8:10];eye=max(1.,float(np.linalg.norm(right-left)));center=(right+left)/2;axis=(left-right)/eye
    asym=abs(float(np.dot(nose-center,axis)))/eye;centered=max(0.,1.-2.*asym);spread=min(1.,eye/max(1.,.35*c));front=float(np.clip(row[-1]*centered*spread,0.,1.));candidates.append((front,box))
   if not candidates:return None,0.
   front,box=max(candidates,key=lambda z:z[0]);return box,front
  gray=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY)
  faces=self.faces.detectMultiScale(gray,scaleFactor=1.1,minNeighbors=3,minSize=(14,14)) if not self.faces.empty() else []
  if len(faces)!=1:return None,0.
  a,b,c,d=map(float,faces[0]);return (x+a*sx,y+b*sy,x+(a+c)*sx,y+(b+d)*sy),.65

def current_snapshot(root,name):
 if root is None:return None
 p=Path(root)
 try:
  meta=json.loads((p/f'{name}.json').read_text())
  ts=dt.datetime.fromisoformat(meta['observedAt'].replace('Z','+00:00'));age=(dt.datetime.now(dt.timezone.utc)-ts).total_seconds()
  if not 0<=age<=.45:return None
  raw=(p/f'{name}.jpg').read_bytes()
  if len(raw)>1500000 or hashlib.sha256(raw).hexdigest()!=meta.get('sha256'):return None
  im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
  if im is None:return None
  return ('snapshot',int(ts.timestamp()*1000),time.monotonic()-age,im)
 except (ValueError,KeyError,OSError):return None

def current_http_snapshot(url,name):
 u=urlsplit(url)
 if u.scheme!='http' or u.hostname not in ('127.0.0.1','localhost') or u.path!='/v1/camera/'+name+'/latest' or not u.port or u.query or u.fragment or u.username or u.password:return None
 c=HTTPConnection(u.hostname,u.port,timeout=.2)
 try:
  c.request('GET',u.path,headers={'Cache-Control':'no-store'});r=c.getresponse();length=int(r.getheader('Content-Length','0'));sha=r.getheader('x-housebot-frame-sha256','');stamp=r.getheader('x-housebot-observed-at','')
  if r.status!=200 or r.getheader('Content-Type','').split(';')[0]!='image/jpeg' or r.getheader('x-housebot-world-geometry-eligible')!='false' or not 4<=length<=1000000 or not re.fullmatch(r'[a-f0-9]{64}',sha):return None
  ts=dt.datetime.fromisoformat(stamp.replace('Z','+00:00'));age=(dt.datetime.now(dt.timezone.utc)-ts).total_seconds()
  if not 0<=age<=.45:return None
  raw=r.read(length+1)
  if len(raw)!=length or hashlib.sha256(raw).hexdigest()!=sha:return None
  image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
  if image is None:return None
  return ('browser-preview',int(ts.timestamp()*1000),time.monotonic()-age,image)
 except (OSError,ValueError,TypeError):return None
 finally:c.close()

def run_session(det,sources,mode,ffmpeg,seconds=0,stop=None,key=None,snapshot_root=None):
 if mode=='none':return
 if hasattr(det,'previous'):det.previous.clear()
 if hasattr(det,'reacquire'):det.reacquire.clear()
 stop=stop or threading.Event();urls={};readers={};director=Director();seen={};cache={};last_eval={};last_fetch={};pending={};snapshots={};pool=None;start=time.monotonic();last_status=0;last_output=None;last_produced=None;last_metric=0;last_was_current=False
 metrics={'produced':0,'expired':0,'empty':0,'nativeSwitches':0,'nativeHandoffs':0,'nativeHandoffTimeouts':0,'totalHandoffWaitMs':0,'sources':{},'publishedBySource':{},'displaySwitches':0,'displaySwitchEvents':[],'nativeDecoderStarts':0}
 def send(data):
  if not stop.is_set():print(json.dumps(({'sessionKey':key} if key is not None else {})|data,separators=(',',':')),flush=True)
 def checkpoint(now,finished=False):
  nonlocal last_metric
  if snapshot_root is None or (not finished and now-last_metric<2):return
  last_metric=now;p=Path(snapshot_root).parent/'host-cutout-status.json';tmp=p.with_suffix('.tmp')
  try:tmp.write_text(json.dumps({'at':dt.datetime.now(dt.timezone.utc).isoformat(),'active':not finished,'mode':mode,'native':director.current if director.current in readers else None,'nativeDecoders':list(readers),'elapsed':round(now-start,3),**metrics},separators=(',',':')));os.replace(tmp,p)
  except OSError:pass
 def fresh(sample,now):return sample is not None and 0<=time.monotonic()-sample[2]<=.4
 def available(n,now):
  # Prefer native decoded frame; snapshot broker remains usable while a native
  # stream starts or reconnects. Never block the inference lane fetching snapshots.
  r=readers.get(n);native=r.last if r else None
  return native if fresh(native,now) else snapshots.get(n) if fresh(snapshots.get(n),now) else None
 try:
  for entry in sources:
   name,url=entry.split('=',1)
   if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',name) or name in urls:raise ValueError('invalid registered source')
   urls[name]=url
  if not urls:raise ValueError('no registered cameras')
  pool=ThreadPoolExecutor(max_workers=min(4,len(urls)),thread_name_prefix='cutout-snapshot')
  # Decoder lifetimes belong to the accepted session, not the scoring director.
  # The director switches images immediately among already-warm streams, while
  # detection remains one serialized GPU inference lane and memory is latest-only.
  for n,u in urls.items():
   if urlsplit(u).scheme=='rtsp':
    readers[n]=LatestReader(n,u,ffmpeg,gpu=det.device.startswith('cuda'));metrics['nativeDecoderStarts']+=1
  while not stop.is_set() and (not seconds or time.monotonic()-start<seconds):
   now=time.monotonic();checkpoint(now);selected=director.current
   cur=cache.get(selected);current_good=cur is not None and 0<=now-cur.captured<=.45
   for n,f in list(pending.items()):
    if not f.done():continue
    pending.pop(n)
    try:s=f.result()
    except (OSError,ValueError,RuntimeError):s=None
    if s is not None:snapshots[n]=s
   for n,u in urls.items():
    r=readers.get(n)
    if r and fresh(r.last,now):continue
    interval=.18 if n==selected or not current_good else .5
    if n not in pending and now-last_fetch.get(n,0)>=interval:
     last_fetch[n]=now;pending[n]=pool.submit(current_http_snapshot,u,n) if urlsplit(u).scheme=='http' else pool.submit(current_snapshot,snapshot_root,n)
   options={n:s for n in urls if (s:=available(n,now)) is not None and (s[0],s[1])!=seen.get(n)}
   if not options:stop.wait(.012);continue
   interval=.5 if current_good else .18
   alt=[n for n in options if n!=selected and now-last_eval.get(n,0)>=interval]
   if selected in options and not last_was_current:src=selected
   elif alt:src=min(alt,key=lambda n:last_eval.get(n,0))
   elif selected in options:src=selected
   elif selected is None or not current_good:src=min(options,key=lambda n:last_eval.get(n,0))
   else:stop.wait(.008);continue
   sample=options[src];last_was_current=src==selected;last_eval[src]=now;seen[src]=(sample[0],sample[1]);cand=det.infer(src,sample,mode,refresh=lambda:available(src,time.monotonic())) if isinstance(det,MaskModel) else det.infer(src,sample,mode)
   if isinstance(det,MaskModel):seen[src]=det.last_stats.get('consumed',seen[src])
   m=metrics['sources'].setdefault(src,{'inferences':0,'selected':0,'noPerson':0,'ambiguous':0});m['inferences']+=1
   outcome=getattr(det,'last_stats',{}).get('result')
   if cand is not None:
    m['selected']+=1;m['lastFrontScore']=round(cand.front,3);m['lastMaskPixels']=int(np.count_nonzero(cand.mask>=.5));cache[src]=cand
    if getattr(det,'last_stats',{}).get('reacquire'):m['reacquired']=m.get('reacquired',0)+1
   elif outcome=='ambiguous-person':m['ambiguous']+=1
   else:m['noPerson']+=1
   now=time.monotonic();candidates=[v for v in cache.values() if 0<=now-v.captured<=.45];result=director.frame(candidates,mode,now)
   if result is None:
    if last_output is not None or now-last_status>1:send({'type':'empty','mode':mode});last_status=now;metrics['empty']+=1
    last_output=None;continue
   image,meta=result;framekey=(meta['source'],meta['epoch'],meta['sequence'])
   if framekey==last_produced:continue
   ok,jpeg=cv2.imencode('.jpg',image,[cv2.IMWRITE_JPEG_QUALITY,84])
   if not ok:continue
   age=(time.monotonic()-cache[meta['source']].captured)*1000
   if age>450:metrics['expired']+=1;continue
   if last_produced is not None and last_produced[0]!=framekey[0]:
    metrics['displaySwitches']+=1;metrics['displaySwitchEvents']=(metrics['displaySwitchEvents']+[{'elapsedMs':round((now-start)*1000),'from':last_produced[0],'to':framekey[0]}])[-12:]
   last_produced=framekey;last_output=framekey
   send({'type':'cutout','jpeg':base64.b64encode(jpeg.tobytes()).decode(),'ageMs':round(age,1),**meta});metrics['produced']+=1;metrics['publishedBySource'][meta['source']]=metrics['publishedBySource'].get(meta['source'],0)+1
 finally:
  if pool:pool.shutdown(wait=True,cancel_futures=True)
  closers=[threading.Thread(target=r.close,daemon=True) for r in readers.values()]
  for t in closers:t.start()
  for t in closers:t.join(timeout=3)
  checkpoint(time.monotonic(),True)
def main():
 p=argparse.ArgumentParser();p.add_argument('--source',action='append',default=[],help='registered id=loopback RTSP URL');p.add_argument('--mode',choices=['full','face','none'],default='full');p.add_argument('--model',required=True);p.add_argument('--device',default='cpu');p.add_argument('--imgsz',type=int,default=640);p.add_argument('--ffmpeg',required=True);p.add_argument('--seconds',type=float,default=0);p.add_argument('--daemon',action='store_true');p.add_argument('--snapshot-root');p.add_argument('--face-model');a=p.parse_args()
 if a.mode=='none' and not a.daemon:return
 det=MaskModel(a.model,a.device,a.imgsz,a.face_model);det.warm()
 if not a.daemon:return run_session(det,a.source,a.mode,a.ffmpeg,a.seconds,snapshot_root=a.snapshot_root)
 print(json.dumps({'type':'ready'}),flush=True)
 worker=None;stop=None
 def end():
  nonlocal worker,stop
  if stop:stop.set()
  if worker:worker.join(timeout=4)
  if worker and worker.is_alive():raise RuntimeError('Previous camera session did not close')
  worker=None;stop=None
 for line in sys.stdin:
  try:
   if len(line)>16384:continue
   msg=json.loads(line);action=msg.get('action')
   if action=='close':break
   if action=='stop':end();continue
   if action!='start':continue
   key=msg.get('sessionKey');mode=msg.get('mode');sources=msg.get('sources')
   if not isinstance(key,str) or not 0<len(key)<=200 or mode not in ('full','face') or not isinstance(sources,list) or not all(isinstance(s,str) for s in sources):continue
   end();stop=threading.Event();worker=threading.Thread(target=run_session,args=(det,sources,mode,a.ffmpeg,0,stop,key,a.snapshot_root),daemon=True);worker.start()
  except (ValueError,TypeError,RuntimeError) as e:print(json.dumps({'type':'error','reason':type(e).__name__}),flush=True)
 end()
if __name__=='__main__':main()





