"""Optional independent ambient noise reduction. No AEC state, no AGC/VAD,
no capture or audio route control. Native Speex processing adds one 10ms frame
of algorithmic delay, explicitly accounted by caller."""
import ctypes as C
from pathlib import Path
import numpy as np
class AmbientDenoiser:
 delay_samples=160
 def __init__(self,noise_suppress_db=-15):
  if not isinstance(noise_suppress_db,int)or not -40<=noise_suppress_db<=0:raise ValueError("noise suppression dB")
  dll=Path(__file__).resolve().parent/"aec-speexdsp-build"/"build"/"Release"/"libspeexdsp.dll"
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
