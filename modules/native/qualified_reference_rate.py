"""Native fractional-rate reference adapter; no PCM retention, no clock invention.
Uses existing NativeClockAlignment source-domain and waveform proof. The native
reference ring remains the original clock basis; only filter input is converted.
"""
import ctypes as C, math, time, json
from fractions import Fraction
from pathlib import Path
import numpy as np
from qualified_native_clock_alignment import NativeClockAlignment,F

RATE=16000

class NativeFractional:
 def __init__(self,lib,ratio):
  I=C.c_uint32;P=C.c_void_p;S=C.POINTER(C.c_int16);self.lib=lib
  lib.speex_resampler_init_frac.argtypes=[I,I,I,I,I,C.c_int,C.POINTER(C.c_int)];lib.speex_resampler_init_frac.restype=P
  lib.speex_resampler_set_rate_frac.argtypes=[P,I,I,I,I];lib.speex_resampler_set_rate_frac.restype=C.c_int
  lib.speex_resampler_process_int.argtypes=[P,I,S,C.POINTER(I),S,C.POINTER(I)];lib.speex_resampler_process_int.restype=C.c_int
  lib.speex_resampler_skip_zeros.argtypes=[P];lib.speex_resampler_skip_zeros.restype=C.c_int
  lib.speex_resampler_destroy.argtypes=[P];lib.speex_resampler_destroy.restype=None
  a,b=self.fraction(ratio);e=C.c_int()
  self.state=lib.speex_resampler_init_frac(1,a,b,round(ratio*RATE),RATE,5,C.byref(e));self.rate=(a,b)
  if not self.state or e.value:raise RuntimeError("native fractional init")
  if lib.speex_resampler_skip_zeros(self.state):self.close();raise RuntimeError("native fractional phase")
 @staticmethod
 def fraction(ratio):
  if not math.isfinite(ratio) or ratio<=0:raise ValueError("native rate invalid")
  # SpeexDSP 1.2.1 uses uint32 for phase conversion. Denominator
  # products <=65535^2 cannot overflow this installed native API.
  q=Fraction(ratio).limit_denominator(65535);return q.numerator,q.denominator
 def update(self,ratio):
  a,b=self.fraction(ratio)
  if (a,b)!=self.rate:
   if self.lib.speex_resampler_set_rate_frac(self.state,a,b,round(ratio*RATE),RATE):raise RuntimeError("native rate update")
   self.rate=(a,b)
 def process(self,x):
  v=np.ascontiguousarray(x,dtype=np.int16);o=np.empty(F,np.int16);a=C.c_uint32(len(v));b=C.c_uint32(F);ptr=C.POINTER(C.c_int16)
  if self.lib.speex_resampler_process_int(self.state,0,v.ctypes.data_as(ptr),C.byref(a),o.ctypes.data_as(ptr),C.byref(b)):raise RuntimeError("native fractional process")
  return a.value,o[:b.value]
 def close(self):
  if self.state:self.lib.speex_resampler_destroy(self.state);self.state=None

def basis(s,mic):
 # Actual endpoint/acquisition epoch and held waveform offset/lead. A confirmed
 # new acoustic path is also a new alignment basis, never inferred from rate.
 return (s.get('referenceGeneration'),s.get('endpointUid'),s.get('groupEpoch'),s.get('groupRevision'),s.get('heldOffset'),s.get('heldLeadSamples'),mic.get('epoch'),mic.get('session'))

class Cursor:
 def __init__(self,lib,key,s,ratio):
  self.key=key;self.next_mic=s['micSampleCount']-F
  self.index=self.next_mic+s['heldOffset']+s['heldLeadSamples'];self.rate=ratio
  self.native=NativeFractional(lib,ratio)
 def step(self,ref,s,ratio):
  if self.next_mic!=s['micSampleCount']-F:raise ValueError("capture frame discontinuity")
  # Speex Q5 uses an 80-tap base filter. Give native processing available
  # lookahead, not invented samples; its consumed count is authoritative.
  # Existing 12-second history and 80-ms frame constrain this bounded read.
  available=min(ref.end-self.index,math.ceil(F*ratio)+80)
  if available<=0:raise ValueError("reference samples unavailable")
  x=ref.get(self.index,available,s['referenceGeneration'])
  if x is None:raise ValueError("reference generation/range unavailable")
  self.native.update(ratio);used,out=self.native.process(x)
  if len(out)!=F or used<=0:raise ValueError("native reference output incomplete")
  self.index+=used;self.next_mic+=F;self.rate=ratio
  return out,used
 def close(self):self.native.close()

class QualifiedReferenceRates:
 def __init__(self,refs,hub_file,domains,box_clock_peer,lib=None):
  self.refs=refs;self.hub_file=Path(hub_file);self.domains=dict(domains);self.box_peer=box_clock_peer
  self.lib=lib or C.CDLL(str(Path(__file__).resolve().parent/"aec-speexdsp-build/build/Release/libspeexdsp.dll"))
  self.align=NativeClockAlignment();self.cursors={};self.latest={};self.last_check=0.
 def reset(self):
  for c in self.cursors.values():c.close()
  self.cursors.clear();self.latest.clear();self.align=NativeClockAlignment();self.last_check=0.
 def drop(self,k):
  c=self.cursors.pop(k,None)
  if c:c.close()
  self.latest.pop(k,None);return bool(c)
 def proofs(self,src,capture):
  now=time.monotonic()
  # Existing clock estimator and persistence are independent of the DSP
  # sample path. Re-evaluate on the same cadence as existing hub snapshots.
  if now-self.last_check<.4:return
  self.last_check=now;self.latest={}
  try:
   hub=json.loads(self.hub_file.read_text())
   if abs(time.time()*1000-hub["at"])>1500:return
  except (OSError,ValueError,KeyError,TypeError):return
  info={'captureClock':capture,'sources':src}
  for k,(domain,peer,partner) in self.domains.items():
   s=src.get(k)
   if not s:continue
   try:
    opts={'domain':domain};v=dict(s)
    if domain=='group-hub':
     clk=next(x for x in hub['devices'] if x['id']==peer)['actual']['clock']
     if not clk.get('synced'):continue
     v['groupClockUncertaintyMs']=clk['uncertaintyMs']
     opts.update(box_affine=hub['clockShadow'][self.box_peer]['affineClockProof'],hub_now=hub['hubTimeMs'])
    if domain=='remote-native':
     opts.update(source_affine=hub['clockShadow'][peer]['affineClockProof'],box_affine=hub['clockShadow'][self.box_peer]['affineClockProof'],hub_now=hub['hubTimeMs'],peer_pair=src[partner])
    q=self.align.verify(info,k,v,**opts)
    if q.get('state')=='measured' and q.get('waveformBasisEligible'):
     self.latest[k]=(basis(s,capture.get('processedAnchor') or {}),q)
   except (ValueError,KeyError,TypeError,StopIteration,ArithmeticError):pass
 def prepare(self,far,src,capture):
  if not isinstance(capture,dict):capture={}
  self.proofs(src,capture);changed=set();mic=capture.get('processedAnchor') or {}
  for k in self.domains:
   s=src.get(k,{})
   b=basis(s,mic);c=self.cursors.get(k);proof=self.latest.get(k)
   if c and c.key!=b:
    if self.drop(k):changed.add(k)
    c=None
   # Do not invent a clock on unqualified evidence. Temporary estimator
   # uncertainty keeps a prior measured ratio only on the exact same basis.
   q=proof[1] if proof and proof[0]==b else None
   if not c:
    if k not in far or not q:continue
    try:c=Cursor(self.lib,b,s,q['ratio']);self.cursors[k]=c
    except (RuntimeError,ValueError,ArithmeticError):continue
   ratio=q['ratio'] if q else c.rate
   # Keep phase through verified quiet when ring PCM exists. If unavailable
   # data creates a true discontinuity, remove only this corrected cursor.
   if k not in far and not (s.get('mode')=='silent-reference' and s.get('referenceVerified')):
    if self.drop(k):changed.add(k)
    continue
   try:
    out,used=c.step(self.refs[k],s,ratio)
    if k in far:far[k]=out
    s['referenceRateCorrection']={'state':'measured' if q else 'held-qualified','relativeRate':ratio,'ratioNumerator':c.native.rate[0],'ratioDenominator':c.native.rate[1],'effectiveRate':c.native.rate[0]/c.native.rate[1],'representationErrorPpm':(c.native.rate[0]/c.native.rate[1]-ratio)*1e6,'sourceSamplesConsumed':used,'nextSourceIndex':c.index,'proofWidthPpm':q.get('relativeRateWidthPpm') if q else None}
    if k in far:s['referenceRms']=float(np.sqrt(np.mean(out.astype(float)**2)))
   except (ValueError,RuntimeError,ArithmeticError):
    if self.drop(k):changed.add(k)
    s['referenceRateCorrection']={'state':'baseline-after-reference-discontinuity'}
  return changed
