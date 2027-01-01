"""Bounded LAN speaker reference + measured alignment + native SpeexDSP.
No audio is written to disk; PC mic never leaves the PC.
"""
import collections,json,subprocess,threading,time,os,re
from pathlib import Path
import numpy as np
from scipy import signal
from speex_echo_local import Echo,RATE
FRAME=1280
ROOT=Path(__file__).resolve().parents[1]
class ReferenceBuffer:
 def __init__(self,seconds=12):
  self.data=np.zeros(int(seconds*RATE),dtype=np.int16);self.end=0;self.generation=0;self.lock=threading.Lock();self.last=0.
 def discontinuity(self):
  with self.lock:self.end=0;self.generation+=1;self.last=0.
 def append(self,pcm):
  x=np.asarray(pcm,dtype=np.int16)
  if not len(x):return
  with self.lock:
   at=self.end%len(self.data);n=min(len(x),len(self.data)-at);self.data[at:at+n]=x[:n]
   if n<len(x):self.data[:len(x)-n]=x[n:]
   self.end+=len(x);self.last=time.monotonic()
 def snapshot(self,count):
  with self.lock:
   stop=self.end;start=max(0,stop-min(count,len(self.data)));a=start%len(self.data);n=min(stop-start,len(self.data)-a)
   return self.generation,start,stop,np.concatenate((self.data[a:a+n],self.data[:stop-start-n])),self.last
 def get(self,start,count,generation):
  with self.lock:
   if generation!=self.generation or start<max(0,self.end-len(self.data)) or start+count>self.end:return None
   a=start%len(self.data);n=min(count,len(self.data)-a)
   return np.concatenate((self.data[a:a+n],self.data[:count-n]))
class RainReference(ReferenceBuffer):
 def __init__(self):super().__init__();self.closed=False;self.proc=None;self.failure=None;self.stage="starting";self.thread=threading.Thread(target=self._run,daemon=True,name='speaker-reference');self.thread.start()
 def _run(self):
  flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
  while not self.closed:
   try:
    self.stage="config"
    node=str(Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"nodejs"/"node.exe")
    if not Path(node).is_file():node="node"
    cfg=json.loads(subprocess.check_output([node,'--input-type=module','-e',"import {machine as m} from './config/machines.mjs';console.log(JSON.stringify({target:m.mediaPiSshTarget,pin:m.mediaPiPinnedHost}))"],cwd=ROOT,creationflags=flags,stdin=subprocess.DEVNULL,timeout=8))
    self.stage='discover'
    exe=str(Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'OpenSSH'/'ssh.exe')
    if not Path(exe).is_file():exe='ssh'
    ssh=[exe,'-n','-T','-o','BatchMode=yes','-o','ConnectTimeout=5','-o','StrictHostKeyChecking=yes','-o','HostKeyAlias='+cfg['pin'],cfg['target']]
    raw=subprocess.check_output(ssh+['pactl list short sources'],creationflags=flags,stdin=subprocess.DEVNULL,timeout=8,text=True)
    monitors=[x.split()[1] for x in raw.splitlines() if len(x.split())>1 and x.split()[1].startswith('bluez_output.') and x.split()[1].endswith('.monitor')]
    if len(monitors)!=1 or not re.fullmatch(r'[A-Za-z0-9_.:-]+',monitors[0]):raise RuntimeError('No unambiguous monitor')
    self.discontinuity()
    p=subprocess.Popen(ssh+['parec --raw --device='+monitors[0]+' --format=s16le --rate=16000 --channels=1 --latency-msec=40'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,creationflags=flags,bufsize=0)
    self.proc=p;self.stage='stream';self.failure=None;buf=bytearray()
    while not self.closed:
     part=p.stdout.read(FRAME*2-len(buf))
     if not part:break
     buf.extend(part)
     if len(buf)==FRAME*2:self.append(np.frombuffer(buf,dtype='<i2').copy());buf.clear()
   except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:self.failure=type(e).__name__ + (':' + str(e.returncode) if isinstance(e,subprocess.CalledProcessError) else '')
   finally:
    p=self.proc;self.proc=None
    if p and p.poll() is None:p.terminate()
    self.discontinuity()
   if not self.closed:time.sleep(1.0)
 def close(self):
  self.closed=True
  if self.proc and self.proc.poll() is None:self.proc.terminate()
class AlignedEcho:
 def __init__(self,reference,echo=None):
  self.ref=reference;self.echo=echo or Echo();self.sos=signal.butter(3,[180,3500],btype='bandpass',fs=RATE,output='sos')
  self.reset_capture()
 def reset_capture(self):
  self.count=0;self.mics=collections.deque(maxlen=16);self.generation=-1;self.offset=None;self.candidate=None;self.confirmed=0;self.last_estimate=None;self.trained=0;self.correlation=0.;self.echo.reset()
 def _estimate(self):
  if len(self.mics)<12:return
  generation,start,stop,r,stamp=self.ref.snapshot(4*RATE)
  if generation!=self.generation:
   self.generation=generation;self.offset=self.candidate=None;self.confirmed=0;self.trained=0;self.echo.reset()
  if len(r)<2*RATE:return
  near=np.concatenate(list(self.mics))[-12000:];nstart=self.count-len(near)
  a=signal.sosfilt(self.sos,r.astype(np.float32)/32768);b=signal.sosfilt(self.sos,near.astype(np.float32)/32768)
  a4=a[::4];b4=b[::4];n=len(b4)
  if np.sqrt(np.mean(b4*b4))<.0004 or np.sqrt(np.mean(a4*a4))<.0004:return
  corr=signal.correlate(a4,b4,mode='valid',method='fft');energy=np.sqrt(np.maximum(signal.fftconvolve(a4*a4,np.ones(n),mode='valid'),0)*np.sum(b4*b4)+1e-12)
  coef=corr/energy
  if not len(coef):return
  if self.offset is not None:
   expect=(nstart+self.offset-start)//4;lo=max(0,expect-600);hi=min(len(coef),expect+601)
   if hi>lo:idx=lo+int(np.argmax(np.abs(coef[lo:hi])))
   else:idx=int(np.argmax(np.abs(coef)))
  else:idx=int(np.argmax(np.abs(coef)))
  c=float(abs(coef[idx]));self.correlation=c
  if c<.32:return
  # Refine the coarse match at the original sample rate.
  coarse=idx*4;opts=[]
  for j in range(max(0,coarse-8),min(len(a)-len(b),coarse+8)+1):
   x=a[j:j+len(b)];opts.append((abs(float(np.dot(x,b)))/(np.linalg.norm(x)*np.linalg.norm(b)+1e-12),j))
  if not opts:return
  score,best=max(opts);offset=start+best-nstart
  if self.candidate is None or abs(offset-self.candidate)>1280:self.candidate=offset;self.confirmed=1;return
  self.candidate=int(round((self.candidate+offset)/2));self.confirmed+=1;self.last_estimate=self.count
  if self.offset is None:
   self.offset=self.candidate;self.trained=0;self.echo.reset()
  # A modest bulk correction when repeated alignment is materially different.
  elif self.confirmed>=3 and abs(self.candidate-self.offset)>1920:
   self.offset=self.candidate;self.trained=0;self.echo.reset();self.confirmed=0
 def process(self,raw):
  near=np.asarray(raw,dtype=np.int16)
  if len(near)!=FRAME:return near,{'mode':'passthrough','reason':'frame size'}
  self.count+=len(near);self.mics.append(near.copy())
  if len(self.mics)>=12 and ((self.count//FRAME)%5==0):self._estimate()
  info={'referenceSamples':self.ref.end,'referenceGeneration':self.ref.generation,'referenceStage':getattr(self.ref,'stage',None),'referenceFailure':getattr(self.ref,'failure',None),'micBufferFrames':len(self.mics),'mode':'passthrough','correlation':round(self.correlation,3),'aligned':self.offset is not None,'trainedMs':self.trained*1000//RATE}
  # A sustained digitally quiet playback monitor means no speaker echo needs removal.
  # This is not a statement that the room is quiet, and never substitutes missing reference.
  if self.ref.end>=2*RATE and time.monotonic()-self.ref.last<.5:
   gen,lo,hi,recent,stamp=self.ref.snapshot(2*RATE)
   if len(recent)==2*RATE and np.max(np.abs(recent.astype(np.int32)))<=12:
    info.update(mode='silent-reference',referenceRms=float(np.sqrt(np.mean(recent.astype(float)**2))))
    return near,info
  if self.offset is None or self.ref.generation!=self.generation:return near,info
  # Feed the render reference about 60 ms before its dominant echo; the
  # native adaptive filter learns the remaining physical impulse response.
  end_index=self.count-len(near)+self.offset+960
  far=self.ref.get(end_index,len(near),self.generation)
  if far is None:return near,info
  if time.monotonic()-self.ref.last>1.0:return near,info
  result=self.echo.process(near,far);self.trained+=len(near)
  fr=float(np.sqrt(np.mean(far.astype(np.float64)**2)));nr=float(np.sqrt(np.mean(near.astype(np.float64)**2)));rr=float(np.sqrt(np.mean(result.astype(np.float64)**2)))
  info.update(referenceRms=round(fr,2),nearRms=round(nr,2),residualRms=round(rr,2),trainedMs=self.trained*1000//RATE)
  if self.trained<RATE or fr<8 or rr>nr*1.18+8:return near,info
  info['mode']='cancelled';return result,info
 def close(self):self.echo.close()
