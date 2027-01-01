"""Thin ctypes binding to the pinned native SpeexDSP echo canceller."""
import ctypes as C
from pathlib import Path
import numpy as np
RATE=16000
FRAME=160
class Echo:
 def __init__(self,dll=None,filter_ms=350,frame=FRAME):
  self.frame=frame
  dll=dll or Path(__file__).resolve().parent/'aec-speexdsp-build'/'build'/'Release'/'libspeexdsp.dll'
  self.lib=C.CDLL(str(dll))
  ptr=C.POINTER(C.c_int16)
  self.lib.speex_echo_state_init.argtypes=[C.c_int,C.c_int];self.lib.speex_echo_state_init.restype=C.c_void_p
  self.lib.speex_echo_ctl.argtypes=[C.c_void_p,C.c_int,C.c_void_p];self.lib.speex_echo_ctl.restype=C.c_int
  self.lib.speex_echo_state_destroy.argtypes=[C.c_void_p]
  self.lib.speex_echo_state_reset.argtypes=[C.c_void_p]
  self.lib.speex_echo_cancellation.argtypes=[C.c_void_p,ptr,ptr,ptr]
  self.state=self.lib.speex_echo_state_init(frame,int(RATE*filter_ms/1000))
  if not self.state:raise RuntimeError('Speex echo initialization failed')
  sr=C.c_int(RATE)
  if self.lib.speex_echo_ctl(self.state,24,C.byref(sr))!=0:raise RuntimeError('Speex sample rate setup failed')
 def reset(self):self.lib.speex_echo_state_reset(self.state)
 def process(self,near,far):
  a=np.ascontiguousarray(near,dtype=np.int16);b=np.ascontiguousarray(far,dtype=np.int16)
  if a.shape!=b.shape or a.ndim!=1 or len(a)%self.frame:raise ValueError('Require equal PCM16 blocks in 10 ms frames')
  out=np.empty_like(a);p=C.POINTER(C.c_int16)
  for i in range(0,len(a),self.frame):
   self.lib.speex_echo_cancellation(self.state,a[i:i+self.frame].ctypes.data_as(p),b[i:i+self.frame].ctypes.data_as(p),out[i:i+self.frame].ctypes.data_as(p))
  return out
 def close(self):
  if self.state:self.lib.speex_echo_state_destroy(self.state);self.state=None
