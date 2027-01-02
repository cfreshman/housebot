"""Optional independent ambient noise reduction. No AEC state, no AGC/VAD,
no capture or audio route control. Native Speex processing adds one 10ms frame
of algorithmic delay, explicitly accounted by caller."""
import ctypes as C
from pathlib import Path
import numpy as np
class AmbientDenoiser:
 delay_samples=160
 provider="speex"
 applied=True
 def __init__(self,noise_suppress_db=-15):
  if not isinstance(noise_suppress_db,int)or not -40<=noise_suppress_db<=0:raise ValueError("noise suppression dB")
  dll=Path(__file__).resolve().parents[2]/"work"/"aec-speexdsp-build"/"build"/"Release"/"libspeexdsp.dll"
  self.lib=C.CDLL(str(dll));self.lib.speex_preprocess_state_init.argtypes=[C.c_int,C.c_int];self.lib.speex_preprocess_state_init.restype=C.c_void_p
  self.lib.speex_preprocess_state_destroy.argtypes=[C.c_void_p];self.lib.speex_preprocess_ctl.argtypes=[C.c_void_p,C.c_int,C.c_void_p];self.lib.speex_preprocess_ctl.restype=C.c_int
  self.lib.speex_preprocess_run.argtypes=[C.c_void_p,C.POINTER(C.c_int16)];self.lib.speex_preprocess_run.restype=C.c_int
  self.state=self.lib.speex_preprocess_state_init(160,16000)
  if not self.state:raise RuntimeError("ambient denoise initialization")
  try:
   for cmd,v in [(0,1),(2,0),(18,noise_suppress_db)]:
    x=C.c_int(v)
    if self.lib.speex_preprocess_ctl(self.state,cmd,C.byref(x))!=0:raise RuntimeError("ambient denoise setting")
  except Exception:self.close();raise
 def __call__(self,pcm):
  x=np.ascontiguousarray(pcm,dtype=np.int16).copy()
  if x.ndim!=1 or len(x)%160:raise ValueError("exact PCM16 10ms frames")
  if not self.state:raise RuntimeError("denoiser closed")
  for i in range(0,len(x),160):self.lib.speex_preprocess_run(self.state,x[i:i+160].ctypes.data_as(C.POINTER(C.c_int16)))
  return x
 def close(self):
  if self.state:self.lib.speex_preprocess_state_destroy(self.state);self.state=None


def denoise_quality(d):
 return {"denoise":getattr(d,"applied",True),"denoiseDelaySamples":getattr(d,"delay_samples",0),"denoiseProvider":getattr(d,"provider","configured-denoiser"),**({"denoiseBufferSamples":d.buffer_samples} if hasattr(d,"buffer_samples") else {})}

class AlignedReuseDenoiser:
 """One call/mic generation; aligned existing Speex (or post-AEC dry) fallback."""
 def __init__(self,reuse,on_release=None):
  self.reuse=reuse;self.on_release=on_release;self.delay_samples=reuse.delay_samples;self.buffer_samples=reuse.buffer_samples;self.provider="reuse-streaming";self.applied=True;self.failed=False
  try:self.fallback=AmbientDenoiser()
  except (OSError,RuntimeError):self.fallback=None
  self.tail=np.zeros(self.delay_samples-(self.fallback.delay_samples if self.fallback else 0),np.int16)
 def __call__(self,pcm):
  x=np.asarray(pcm,dtype=np.int16);baseline=self.fallback(x) if self.fallback else x
  aligned=np.concatenate((self.tail,baseline));self.tail=aligned[len(x):].copy();dry=aligned[:len(x)]
  if not self.failed:
   try:return self.reuse.process(x)
   except RuntimeError:self.failed=True
  self.provider="speex" if self.fallback else "post-aec-dry";self.applied=self.fallback is not None;return dry
 def close(self):
  if self.fallback:self.fallback.close()
  self.reuse.release()

class AmbientDenoiseFactory:
 """Optional explicitly configured runtime prewarms off the existing audio callback."""
 def __init__(self):
  from reuse_streaming_enhancer import ReuseProvider
  self.reuse=ReuseProvider();self.closed=False
 def _rearm(self,provider):
  if not self.closed and provider is self.reuse and provider.failed:
   from reuse_streaming_enhancer import ReuseProvider
   self.reuse=ReuseProvider()
 def __call__(self):
  self._rearm(self.reuse)
  if self.reuse.acquire():return AlignedReuseDenoiser(self.reuse,self._rearm)
  return AmbientDenoiser()
 def close(self):self.closed=True;self.reuse.close()
