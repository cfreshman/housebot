"""Opt-in delayed Jarvis branch; existing call/archives unaffected.
Only verified original baseline pink fallback. No raw voice fallback.
"""
import time,json,queue,threading
from collections import deque
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from aec_multireference_intercom_integrated_candidate import MultiEcho,condition_echo_inputs
from speech_conditioned_agc import SpeechConditionedAGC
from spectral_speech_measurement import BandMeasurement
from causal_residual_evidence import CausalResidualEvidence
from qualified_native_clock_alignment import NativeClockAlignment,F
RATE=16000
@dataclass
class VoiceFrame:
 wall:int
 raw:np.ndarray
 clean:np.ndarray|None
 data:np.ndarray|None
 detector:np.ndarray|None
 gain_info:dict
 aec_info:dict
 context:object
 capture_epoch:int
 capture_start:int
 captured_ms:float
 speech_gain_enabled:bool
 source:str='baseline'
 reason:str=''
 learn_gain:bool=True
def held_basis(s,capture_epoch,capture_start):
 # Reuse only a previously waveform-confirmed path on the same physical
 # route, capture epoch and reference generation. Silence can keep the
 # path warm; it cannot establish or move it.
 g=s.get('referenceGeneration');o=s.get('heldOffset');l=s.get('heldLeadSamples')
 if not s.get('referenceVerified') or any(type(v)is not int for v in (g,o,l)):return None
 return (g,o,l,capture_epoch,capture_start,s.get('endpointUid'),s.get('groupEpoch'),s.get('groupRevision'))

def same_basis(a,b):
 return a is not None and b is not None and a[:4]==b[:4] and a[5:]==b[5:]
class DelayedVerifiedSpeex:
 def __init__(self,refs,hub_file,domains,*,box_clock_peer,target_ms=400,deadline_ms=500,clock=time.perf_counter):
  if not 0<=target_ms<=deadline_ms<=500:raise ValueError('bounded delay')
  self.refs=refs;self.hub_file=Path(hub_file);self.domains=dict(domains);self.box_clock_peer=box_clock_peer;self.target=target_ms;self.deadline=deadline_ms;self.clock=clock
  self.inbox=queue.Queue(maxsize=9);self.out=deque(maxlen=12);self.lock=threading.Lock();self.closed=threading.Event();self.pending=deque(maxlen=9)
  self.align=NativeClockAlignment();self.bank=None;self.key=None;self.expected=None;self.phase={};self.phase_rates={};self.gain=SpeechConditionedAGC(measurement=BandMeasurement());self.evidence=CausalResidualEvidence()
  self.counts={'offered':0,'candidate':0,'fallback':0,'trueGap':0,'queueOverflows':0};self.failure=None;self.hub=None;self.hub_at=-1000.;self.previous_basis={}
  self.thread=threading.Thread(target=self._run,daemon=True,name='shared-buffered-dictation');self.thread.start()
 def now(self):return self.clock()*1000
 def offer(self,f):
  # Original baseline and raw are transient, independent of immediate intercom.
  f=VoiceFrame(f.wall,f.raw.copy(),None if f.clean is None else f.clean.copy(),None if f.data is None else f.data.copy(),None if f.detector is None else f.detector.copy(),dict(f.gain_info),f.aec_info,f.context,f.capture_epoch,f.capture_start,f.captured_ms,f.speech_gain_enabled,learn_gain=f.learn_gain)
  try:self.inbox.put_nowait(f);self.counts['offered']+=1;return True
  except queue.Full:self.counts['queueOverflows']+=1;return False
 def drain(self):
  with self.lock:out=list(self.out);self.out.clear();return out
 def _emit(self,f):
  self.counts['candidate' if f.source=='buffered-speex' else ('fallback' if f.data is not None else 'trueGap')]+=1
  with self.lock:self.out.append(f)
 def _reset(self):
  if self.bank:self.bank.close()
  self.bank=None;self.key=None;self.expected=None;self.phase={};self.phase_rates={};self.gain.reset();self.evidence.reset()
 def _fallback(self,f,reason):
  if reason=='verified-baseline-quiet':
   # Quiet is not a path change. Flush the existing trained acoustic tail;
   # do not discard coefficients on every brief inter-phrase pause.
   if self.bank is not None and self.expected==f.capture_start and self.key[0]==f.capture_epoch:
    sources=f.aec_info.get('sources',{});keys=self.key[1]
    if all(sources.get(k,{}).get('mode')=='silent-reference' and sources.get(k,{}).get('referenceVerified') and sources.get(k,{}).get('heldOffset')==off and sources.get(k,{}).get('referenceGeneration')==gen and sources.get(k,{}).get('heldLeadSamples')==lead for k,gen,off,lead in keys):
     zeros=np.zeros((F,len(keys)),dtype=np.int16);self.bank.process(np.zeros(F,dtype=np.int16),zeros);self.expected+=F
     for k in self.phase:self.phase[k]+=F*self.phase_rates[k]
    else:self._reset()
   else:self._reset()
  else:self._reset()
  f.reason=reason
  if f.data is None:f.source='gap'
  return f
 def _current_clock(self):
  now=self.now()
  if self.hub is None or now-self.hub_at>=100:
   self.hub=json.loads(self.hub_file.read_text());self.hub_at=now
  if abs(time.time()*1000-self.hub['at'])>1500:raise ValueError('hub clock stale')
  return self.hub
 def _prepare(self,f,hub):
  src=f.aec_info.get('sources',{});active=[];now=self.now()
  for name,s in src.items():
   if name in self.domains and self.domains[name][0]=='group-hub':
    try:self.align.observe_group_rate(name,s)
    except (ValueError,TypeError):pass
   if name in self.domains and self.domains[name][0]=='box-qpc':
    try:self.align.observe_local_rate(name,s)
    except (ValueError,TypeError):pass
   key=held_basis(s,f.capture_epoch,f.capture_start)
   prior=self.previous_basis.get(name)
   if key is not None and s.get('mode')=='aligned' and s.get('alignmentConfirmations',0)>=2:self.previous_basis[name]=key
   elif key is not None and s.get('mode')=='silent-reference' and s.get('alignmentHeld') and same_basis(prior,key):self.previous_basis[name]=key
   elif prior is not None and not same_basis(prior,key):self.previous_basis.pop(name,None)
  if f.aec_info.get('mode')=='silent-reference' and f.data is not None:return None,'verified-baseline-quiet'
  # Existing exact frame-level silence proof, not current meter/RMS.
  for name,s in src.items():
   if s.get('mode')=='inactive':continue
   if s.get('mode')=='silent-reference' and s.get('referenceVerified') is True:continue
   if name not in self.refs or name not in self.domains:return None,'source-domain-unqualified'
   domain,peer,partner=self.domains[name];ref=self.refs[name]
   original_gen=s.get('referenceGeneration');off=s.get('heldOffset');lead=s.get('heldLeadSamples')
   if type(original_gen)is not int or ref.generation!=original_gen or type(off)is not int or type(lead)is not int:return None,'capture-reference-epoch-or-path-unavailable'
   prior=self.previous_basis.get(name)
   confirmed=s.get('mode')=='aligned' and s.get('alignmentConfirmations',0)>=1
   if not confirmed and not(same_basis(prior,held_basis(s,f.capture_epoch,f.capture_start)) and 0<=f.capture_start-prior[4]<=8*F and s.get('mode')in ('aligning','unavailable')):return None,'causal-path-unconfirmed'
   # Exact current ring anchor, same source generation only. Never backdate a
   # newly acquired alignment; preserve original held offset and near timestamp.
   latest={**s,**ref.metadata()} if callable(getattr(ref,'metadata',None)) else s
   latest['referenceGeneration']=ref.generation;latest['referenceVerified']=bool(getattr(ref,'verified',False))
   latest['mode']='aligned';latest['heldOffset']=off;latest['heldLeadSamples']=lead
   latest['alignmentConfirmations']=max(1,s.get('alignmentConfirmations',0))
   opts={'domain':domain}
   if domain=='group-hub':
    dev=next((v for v in hub['devices'] if v.get('id')==peer),{})
    clock=dev.get('actual',{}).get('clock',{})
    if not clock.get('synced'):return None,'group-clock-unqualified'
    latest['groupClockUncertaintyMs']=clock.get('uncertaintyMs')
    opts.update(box_affine=hub['clockShadow'][self.box_clock_peer]['affineClockProof'],hub_now=hub['hubTimeMs'])
   if domain=='remote-native':
    other=self.refs.get(partner);osrc=src.get(partner,{})
    if other is None:return None,'paired-reference-unavailable'
    counterpart={**osrc,**other.metadata(),'referenceGeneration':other.generation,'referenceVerified':bool(getattr(other,'verified',False))}
    opts.update(source_affine=hub['clockShadow'][peer]['affineClockProof'],box_affine=hub['clockShadow'][self.box_clock_peer]['affineClockProof'],hub_now=hub['hubTimeMs'],peer_pair=counterpart)
   q=self.align.verify(f.aec_info,name,latest,**opts)
   if q['state']!='measured' or not q['waveformBasisEligible']:return None,'native-clock-or-waveform-unqualified'
   if domain=='remote-native':
    ratefit=latest['nativeSampleRateEvidence'];valid_start=q['referenceSampleEnd']-int(ratefit['spanSeconds']*ratefit['rate'])+F
   elif domain=='group-hub':
    proof=self.align.rates.get((name,original_gen,latest.get('endpointUid'),latest.get('groupRevision'),latest.get('groupEpoch')))
    if not proof:return None,'group-clock-range-unqualified'
    valid_start=proof[0][0]+F
   else:
    # Direct QPC range continuity is tracked in the local clock evidence ring.
    proof=self.align.rates.get((name,original_gen,latest.get('endpointUid')))
    if not proof:return None,'local-clock-range-unqualified'
    valid_start=proof[0][0]+F
   active.append((name,original_gen,off,lead,q['ratio'],valid_start,q['referenceSampleEnd']))
  if not active:return None,'no-proven-active-source'
  if f.aec_info.get('unavailableSources') or f.aec_info.get('missingPhysicalGroupRenderers'):
   # A missing physical renderer absent from exact source plan cannot be omitted.
   if any(k not in src for k in f.aec_info.get('unavailableSources',[])+f.aec_info.get('missingPhysicalGroupRenderers',[])):return None,'missing-physical-source'
  active.sort();common_lead=min(int(v[3]/v[4]) for v in active)
  key=(f.capture_epoch,tuple((v[0],v[1],v[2],v[3])for v in active))
  same=self.key==key and self.expected==f.capture_start
  phase=dict(self.phase) if same else {v[0]:f.capture_start+v[2]+common_lead*v[4]for v in active}
  arrays=[]
  for name,gen,off,lead,ratio,lo_proof,hi_proof in active:
   coords=phase[name]+np.arange(F)*ratio;lo=int(np.floor(coords[0]));hi=int(np.floor(coords[-1]))+2
   if lo<lo_proof or hi>hi_proof:return None,'exact-reference-range-pending'
   pcm=self.refs[name].get(lo,hi-lo,gen)
   if pcm is None or len(pcm)!=hi-lo:return None,'exact-reference-samples-pending'
   arrays.append(np.rint(np.interp(coords-lo,np.arange(len(pcm)),pcm.astype(float))).astype(np.int16))
   phase[name]+=F*ratio
  return (active,key,same,phase,np.column_stack(arrays)),None
 def _process(self,f,plan):
  active,key,same,phase,far=plan
  if not same:
   self._reset();self.bank=MultiEcho(len(active));self.key=key
  clean,_=condition_echo_inputs(self.bank,f.raw,far)
  self.expected=f.capture_start+F;self.phase=phase;self.phase_rates={v[0]:v[4] for v in active}
  src={v[0]:{**f.aec_info['sources'][v[0]],'referenceGeneration':v[1],'referenceVerified':True,'mode':'aligned','referenceRms':float(np.sqrt(np.mean(far[:,i].astype(float)**2)))}for i,v in enumerate(active)}
  fs={v[0]:far[:,i]for i,v in enumerate(active)}
  play=self.evidence.observe_playback(src,f.wall);ev=self.evidence.offer(clean,fs,src,f.wall);ev['legacyFarActive']=bool(any(np.any(v)for v in fs.values())or ev.get('correlation',0)>.1);ev=self.evidence.condition_gain(ev,play)
  data=self.gain.process(clean,learn=f.learn_gain,voice_evidence=ev)
  # Same configured band gain and active playback detector use cleaned pink.
  for name,gen,off,lead,*_ in active:
   key=held_basis(src[name],f.capture_epoch,f.capture_start)
   if key is not None:self.previous_basis[name]=key
  return VoiceFrame(f.wall,f.raw,clean,data,clean.copy(),dict(self.gain.last or {}),f.aec_info,f.context,f.capture_epoch,f.capture_start,f.captured_ms,True,'buffered-speex',learn_gain=f.learn_gain)
 def _run(self):
  try:
   while not self.closed.is_set():
    try:self.pending.append(self.inbox.get(timeout=.01))
    except queue.Empty:pass
    while self.pending:
     f=self.pending[0];age=self.now()-f.captured_ms
     if age<self.target:break
     try:plan,reason=self._prepare(f,self._current_clock())
     except (OSError,ValueError,KeyError,TypeError,ArithmeticError):plan,reason=None,'qualified-reference-unavailable'
     if plan is None and reason and reason.endswith('pending') and age<self.deadline-15:break
     self.pending.popleft()
     if plan is None or age>=self.deadline-15:self._emit(self._fallback(f,reason or 'deadline'));continue
     try:r=self._process(f,plan)
     except (OSError,RuntimeError,ValueError,TypeError,ArithmeticError):r=self._fallback(f,'candidate-processing-failure')
     if self.now()-f.captured_ms>self.deadline:r=self._fallback(f,'candidate-deadline')
     self._emit(r)
   # No delayed capture retained after worker lifetime; ordinary existing gate
   # owns any active session and immediate intercom worker remains separate.
  except Exception as e:self.failure=type(e).__name__
  finally:self._reset();self.pending.clear()
 def status(self):return {**self.counts,'alive':self.thread.is_alive(),'failure':self.failure,'inputDepth':self.inbox.qsize(),'outputDepth':len(self.out),'targetMs':self.target,'deadlineMs':self.deadline}
 def close(self):self.closed.set();self.thread.join(timeout=1)

class VoiceDelayMux:
 def __init__(self,worker,clock=time.perf_counter):
  self.worker=worker;self.clock=clock;self.pending=deque();self.sequence=0;self.results={};self.late=0;self.maxDelay=0.
 def step(self,frame):
  now=self.clock()*1000
  self.pending.append(frame)
  self.worker.offer(frame)
  for got in self.worker.drain():
   key=(got.wall,got.capture_epoch,got.capture_start)
   if any(key==(p.wall,p.capture_epoch,p.capture_start) for p in self.pending):self.results[key]=got
  out=[]
  while self.pending:
   f=self.pending[0];key=(f.wall,f.capture_epoch,f.capture_start);age=now-f.captured_ms
   r=self.results.pop(key,None)
   if r is None and age<480 and len(self.pending)<9 and self.worker.failure is None:break
   self.pending.popleft()
   if r is None or age>500:
    if age>500:self.late+=1
    r=f;r.source='baseline' if f.data is not None else 'gap';r.reason='worker-deadline-or-unqualified'
   self.maxDelay=max(self.maxDelay,max(0,age));out.append(r)
  return out
 def fallback_all(self,frame=None):
  if frame is not None and not any(frame is f for f in self.pending):self.pending.append(frame)
  out=list(self.pending);self.pending.clear();self.results.clear()
  for f in out:f.source='baseline' if f.data is not None else 'gap';f.reason='candidate-disabled'
  return out
 def status(self):return {**self.worker.status(),'mainPending':len(self.pending),'deliveryLateCount':self.late,'maximumDeliveryDelayMs':self.maxDelay}
 def close(self):self.worker.close();self.pending.clear();self.results.clear()




