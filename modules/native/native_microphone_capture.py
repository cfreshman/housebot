"""Optional single native shared-mode mic adapter for existing wake graph.
No device access on import. Explicit endpoint/format and parent lifetime
lease; no second microphone, raw fallback or playback. PCM stays in RAM.
"""
from collections import deque
from dataclasses import dataclass,replace
import hashlib,io,json,math,os,queue,struct,subprocess,threading,time,uuid
from pathlib import Path
import numpy as np
from aec_stream_resample_candidate import CausalPCM16
from aec_reference_block_clock_candidate import ReferenceBlockClock,local_qpc_wall_anchor
from shared_sample_clock_evidence import rate_evidence
NATIVE_PHASES={'entry','endpoint','activate','mix-format','initialize','set-event','capture-service','latency','header','start','read-packet'}
NATIVE_ERROR_TYPES={'COMException','InvalidOperationException','InvalidDataException','IOException','UnauthorizedAccessException','ArgumentException','InvalidCastException','OutOfMemoryException','OverflowException','TypeLoadException','ExternalException','Exception'}
def numeric_native_error(blob):
 try:
  j=json.loads(blob)
  if set(j)=={'type','phase','hresult'} and j['type'] in NATIVE_ERROR_TYPES and j['phase'] in NATIVE_PHASES and type(j['hresult']) is int and -(2**31)<=j['hresult']<2**31:return j
 except (TypeError,ValueError):pass
 return None
def startup_receipt(kind,details):
 # A dedicated latest error receipt survives the existing supervisor rollover.
 # No payload, exception message, device UID, PCM or transcript is persisted.
 root=os.environ.get('LOCALAPPDATA')
 if not root:return
 f=Path(root)/'OrbitLocal'/('jarvis-native-mic-'+kind+'.json')
 try:
  tmp=f.with_suffix('.'+str(os.getpid())+'.tmp')
  tmp.write_text(json.dumps({'at':int(time.time()*1000),'pid':os.getpid(),**details}),encoding='utf-8')
  os.replace(tmp,f)
 except OSError:pass
def exception_receipt(ex):
 tb=ex.__traceback__;rows=[]
 while tb is not None:
  rows.append({'module':Path(tb.tb_frame.f_code.co_filename).name,'line':int(tb.tb_lineno)});tb=tb.tb_next
 return {'type':type(ex).__name__,'locations':rows[-4:]}
FRAME=1280;RATE=16000;PACKET=struct.Struct('<QQII')
FLAG_DISCONTINUITY=1;FLAG_SILENT=2;FLAG_TIMESTAMP_ERROR=4
def validate_header(h,uid,expected_rate=None):
 if not isinstance(h,dict) or h.get('type')!='physical-microphone-pcm' or h.get('source')!='wasapi-capture' or h.get('format')!='f32le' or not isinstance(h.get('endpointUid'),str) or h['endpointUid'].casefold()!=uid.casefold():raise ValueError('exact capture endpoint/header mismatch')
 r=h.get('rate')
 if type(r)is not int or not 8000<=r<=192000 or r*FRAME%RATE or h.get('channels')!=1 or expected_rate is not None and r!=expected_rate:raise ValueError('unsupported or changed exact native mono format')
 if h.get('packetHeader')!='u64 devicePositionFrames,u64 qpcPosition100ns,u32 frames,u32 flags':raise ValueError('exact packet framing mismatch')
 return r
def read_exact(stream,n):
 buf=bytearray()
 while len(buf)<n:
  b=stream.read(n-len(buf))
  if not b:
   if buf:raise EOFError('truncated native packet')
   return None
  buf.extend(b)
 return bytes(buf)
def iter_packets(stream,rate):
 while True:
  h=read_exact(stream,PACKET.size)
  if h is None:return
  pos,qpc,n,flags=PACKET.unpack(h)
  if not 0<n<=2*rate or flags&~7:raise ValueError('invalid native packet metadata')
  body=read_exact(stream,4*n)
  if body is None:raise EOFError('truncated native payload')
  a=np.frombuffer(body,dtype='<f4')
  if not np.isfinite(a).all() or flags&FLAG_SILENT and np.any(a):raise ValueError('invalid native PCM')
  yield pos,qpc,flags,a
@dataclass(frozen=True)
class NativeCaptureAnchor:
 epoch:int;outputSampleStart:int;nativeSampleStart:int|None;nativeSampleEnd:int|None;qpcEndNs:int|None;valid:bool
 nativePacketCount:int;sourceTimestampErrorPackets:int;sourceClockFlagPackets:int=0
 session:str|None=None;arrivalUtcNs:int|None=None;arrivalQpcNs:int|None=None;nativeRate:int|None=None;filterDelayNs:int|None=None
@dataclass(frozen=True)
class CaptureFrame:
 pcm:bytes;anchor:NativeCaptureAnchor
@dataclass(frozen=True)
class CaptureGap:
 reason:str;discardedNativeFrames:int;epoch:int
 pcmContinuous:bool=False;flags:int=0;expectedPosition:int|None=None;packetPosition:int|None=None;missingNativeFrames:int|None=None;nativeTimestampDeltaNs:int|None=None
class NativeMicAssembler:
 def __init__(self,rate):
  if not 8000<=rate<=192000 or rate*FRAME%RATE:raise ValueError('nonintegral frame rate')
  self.rate=rate;self.native_block=rate*FRAME//RATE;self.epoch=0;self.expected_pos=None;self.rate_pairs=deque(maxlen=768);self.rate_cache=None;self.reset()
 def reset(self):
  self.convert=CausalPCM16(self.rate,RATE);c=self.convert
  self.filter_delay_ns=0 if c.h is None else round((len(c.h)-1)/(2*c.down)*1e9/RATE)
  self.clock=ReferenceBlockClock(self.rate,self.native_block,self.filter_delay_ns)
  self.pending=np.empty(0,np.float32);self.segments=deque();self.output=0;self.expected_pos=None;self.expected_qpc_end=None;self.rate_pairs.clear();self.rate_cache=None
 def _consume(self,n):
  valid=True;start=None;end=None;packets=0;errors=0;clock_flags=0;remain=n
  while remain:
   p,n0,ok,timestamp_error,clock_flag=self.segments[0];take=min(n0,remain)
   if packets==0:start=p if ok else None
   packets+=1;valid&=ok;errors+=int(timestamp_error);clock_flags+=int(clock_flag);end=p+take if ok else None
   if take==n0:self.segments.popleft()
   else:self.segments[0]=(p+take,n0-take,ok,timestamp_error,clock_flag)
   remain-=take
  return valid,start if valid else None,end if valid else None,packets,errors,clock_flags
 def push(self,pos,qpc,flags,pcm):
  pcm=np.asarray(pcm)
  if pcm.ndim!=1 or not 0<len(pcm)<=self.rate*2 or not np.isfinite(pcm).all()or flags&~7:raise ValueError('invalid mono packet')
  valid=not bool(flags&FLAG_TIMESTAMP_ERROR) and qpc>0
  # A timestamp error is not itself lost PCM. Position is untrusted on that
  # packet; carry exact observed frame count, not fabricated timestamps.
  # A status flag is not a measured sample-count hole. Keep the actual
  # captured PCM if both device-position and QPC lattices are contiguous.
  # Still invalidate that packet's time/clock fit, expose the actual flag,
  # and never claim certainty about analog continuity.
  position_valid=valid;old_pos=self.expected_pos;old_qpc=self.expected_qpc_end
  delta=pos-old_pos if position_valid and old_pos is not None else None
  qdelta=qpc*100-old_qpc if position_valid and old_qpc is not None else None
  flag=bool(flags&FLAG_DISCONTINUITY)
  contiguous_flag=flag and position_valid and delta==0 and qdelta is not None and abs(qdelta)<=5_000_000
  initial_flag=flag and old_pos is None and len(self.pending)==0 and self.output==0
  gap=(delta is not None and delta!=0) or (flag and not contiguous_flag and not initial_flag)
  result=[]
  if gap:
   dropped=len(self.pending);self.epoch+=1;self.reset();result.append(CaptureGap('native-position-gap' if delta not in (None,0) else 'native-discontinuity-unbounded',dropped,self.epoch,False,flags,old_pos,pos if position_valid else None,max(0,delta) if delta is not None else None,qdelta))
  elif contiguous_flag or initial_flag:
   # Real PCM is retained, but the measured-rate evidence is restarted.
   result.append(CaptureGap('native-clock-flag-contiguous' if contiguous_flag else 'native-startup-flag',0,self.epoch,True,flags,old_pos,pos if position_valid else None,0 if delta==0 else None,qdelta))
   valid=False
  if position_valid:
   actual_pos=pos
   if not valid:self.rate_pairs.clear();self.rate_cache=None
   elif self.rate_pairs and (pos<=self.rate_pairs[-1][0]or qpc<=self.rate_pairs[-1][1]):self.rate_pairs.clear();self.rate_cache=None
   if valid and (not self.rate_pairs or pos-self.rate_pairs[-1][0]>=self.native_block):self.rate_pairs.append((pos,qpc)) # one actual anchor per existing 80ms sample lattice
  else:
   actual_pos=self.expected_pos if self.expected_pos is not None else pos
   self.rate_pairs.clear();self.rate_cache=None
  anchors=self.clock.push(qpc*100 if valid else 0,len(pcm),discontinuity=gap,valid=valid)
  self.expected_pos=actual_pos+len(pcm) if position_valid or self.expected_pos is not None else None
  self.expected_qpc_end=qpc*100+round(len(pcm)*1e9/self.rate) if position_valid else None
  self.pending=np.concatenate((self.pending,pcm.astype(np.float32,copy=False)));self.segments.append((actual_pos,len(pcm),valid,not position_valid,contiguous_flag or initial_flag))
  converted=[]
  while len(self.pending)>=self.native_block:
   x=self.pending[:self.native_block];self.pending=self.pending[self.native_block:]
   ok,ns,ne,packets,errors,clock_flags=self._consume(self.native_block);y=self.convert.process(x)
   if len(y)!=FRAME:raise ValueError('exact wake frame adaptation failed')
   converted.append((y,ok,ns,ne,packets,errors,clock_flags))
  if len(converted)!=len(anchors):raise ValueError('native sample/timestamp frame count diverged')
  for (y,ok,ns,ne,packets,errors,clock_flags),t in zip(converted,anchors):
   valid_anchor=bool(ok and t is not None)
   anchor=NativeCaptureAnchor(self.epoch,self.output,ns if valid_anchor else None,ne if valid_anchor else None,t if valid_anchor else None,valid_anchor,packets,errors,clock_flags)
   result.append(CaptureFrame(y.tobytes(),anchor));self.output+=FRAME
  return result
 def clock_status(self):
  now=time.monotonic()
  if self.rate_cache and now-self.rate_cache[0]<1:return self.rate_cache[1]
  data=list(self.rate_pairs)
  if data:
   i0,t0=data[0];proof=rate_evidence([((t-t0)/1e7,i-i0)for i,t in data],self.rate)
  else:proof={'state':'unavailable'}
  q={**proof,'nativeRate':self.rate,'streamEpoch':self.epoch,'basis':'WASAPI capture devicePosition/QPC100ns exact packet anchors; not acoustic emission','outputRate':RATE,'filterDelayNs':self.filter_delay_ns}
  self.rate_cache=(now,q);return q
class NativeMicCapture:
 """Context manager for exactly one authorized existing wake source."""
 def __init__(self,uid,exe,expected_rate,exe_sha256,dll_sha256,on_frame,on_gap,on_error):
  self.uid=uid;self.exe=Path(exe);self.expected_rate=expected_rate;self.exe_sha=exe_sha256;self.dll_sha=dll_sha256;self.on_frame=on_frame;self.on_gap=on_gap;self.on_error=on_error;self.proc=None;self.thread=None;self.stderr_thread=None;self.assembler=None;self.closed=threading.Event();self.ready=threading.Event();self.failed=None;self.latest_anchor=None;self.lock=threading.Lock();self.capture_schedule=None;self.capture_session=str(uuid.uuid4())
 def _validate_binary(self):
  if not self.uid or hashlib.sha256(self.exe.read_bytes()).hexdigest().casefold()!=self.exe_sha.casefold():raise ValueError('native mic apphost hash changed')
  dll=self.exe.with_suffix('.dll')
  if hashlib.sha256(dll.read_bytes()).hexdigest().casefold()!=self.dll_sha.casefold():raise ValueError('native mic managed code hash changed')
 def describe(self):
  self._validate_binary()
  r=subprocess.run([str(self.exe),'describe','--device-uid',self.uid],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=8,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  if r.returncode:
   receipt=numeric_native_error(r.stderr[:1024]);
   if receipt:startup_receipt('helper-error',receipt)
   raise RuntimeError('native describe failed')
  h=json.loads(r.stdout);validate_header(h,self.uid,self.expected_rate);return h
 def __enter__(self):
  self._validate_binary()
  self.proc=subprocess.Popen([str(self.exe),'capture','--device-uid',self.uid,'--parent-lease-stdin','--approved-single-wake-capture'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  self.stderr_thread=threading.Thread(target=self._read_error,daemon=True,name='native-mic-init-receipt');self.stderr_thread.start()
  self.thread=threading.Thread(target=self._run,daemon=True,name='existing-native-mic-source');self.thread.start()
  if not self.ready.wait(6) or self.failed is not None:
   if self.failed is None:startup_receipt('adapter-error',{'type':'NativeHeaderUnconfirmed'})
   self.__exit__(None,None,None);raise RuntimeError('native capture header not confirmed')
  return self
 def _read_error(self):
  # Only consume a bounded line; discard everything except exact typed schema.
  try:
   b=self.proc.stderr.readline(1024)
   receipt=numeric_native_error(b)
   if receipt:startup_receipt('helper-error',receipt)
  except (OSError,ValueError):pass
 def _run(self):
  try:
   h=json.loads(self.proc.stdout.readline(2048));r=validate_header(h,self.uid,self.expected_rate)
   if h.get('captureTransport')=='async-pipe' and type(h.get('mmcssAudioRegistered')) is bool and type(h.get('mmcssWin32Error')) is int and type(h.get('captureQueueFrames')) is int:
    self.capture_schedule={'transport':'async-pipe','mmcssAudioRegistered':h['mmcssAudioRegistered'],'mmcssWin32Error':h['mmcssWin32Error'],'captureQueueFrames':h['captureQueueFrames']}
   self.assembler=NativeMicAssembler(r);self.ready.set()
   for pos,qpc,flags,pcm in iter_packets(self.proc.stdout,r):
    if self.closed.is_set():break
    with self.lock:rows=self.assembler.push(pos,qpc,flags,pcm)
    for z in rows:
     if isinstance(z,CaptureGap):self.on_gap(z)
     else:
      # Retain same callback-receipt clock semantics for existing wake/AEC
      # until explicit future release. Exact ADC end separate metadata.
      arrival_utc_ns=time.time_ns();arrival_qpc_ns=time.perf_counter_ns();wall=arrival_utc_ns/1e6
      anchor=replace(z.anchor,session=self.capture_session,arrivalUtcNs=arrival_utc_ns,arrivalQpcNs=arrival_qpc_ns,nativeRate=r,filterDelayNs=self.assembler.filter_delay_ns)
      adc=local_qpc_wall_anchor().to_utc_ms(anchor.qpcEndNs,'same-box-qpc') if anchor.valid else None
      self.latest_anchor=anchor;self.on_frame(CaptureFrame(z.pcm,anchor),int(wall),adc)
   if not self.closed.is_set():raise EOFError('native capture stopped')
  except Exception as ex:
   if not self.closed.is_set():self.failed=type(ex).__name__;startup_receipt('adapter-error',exception_receipt(ex));self.ready.set();self.on_error(self.failed)
 def status(self,processed_anchor=None):
  with self.lock:q=self.assembler.clock_status() if self.assembler else {'state':'unavailable'}
  z=self.latest_anchor
  if self.capture_schedule is not None:q={**q,'captureScheduling':dict(self.capture_schedule)}
  if q.get('state')=='measured':q={**q,'samplesPerQpcSecond':q['rate']*RATE/self.expected_rate}
  return {'endpointUid':self.uid,'captureClock':q,'latest':None if z is None else dict(vars(z)),'processedAnchor':dict(vars(processed_anchor)) if isinstance(processed_anchor,NativeCaptureAnchor) else None,'failure':self.failed,'phaseBasis':'exact native packet QPC; block timestamp interpolated nominal sample lattice minus known FIR delay'}
 def __exit__(self,*args):
  self.closed.set()
  if self.proc is not None:
   try:self.proc.stdin.close()
   except OSError:pass
   try:self.proc.wait(timeout=3)
   except subprocess.TimeoutExpired:self.proc.terminate();self.proc.wait(timeout=3)
  if self.thread:self.thread.join(timeout=3)
  if self.stderr_thread:self.stderr_thread.join(timeout=3)
