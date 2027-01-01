"""Optional residual suppression of the existing native Speex echo state.
Off by default until measured on actual physical paths. No generic AGC/noise
suppression, no separate microphone or model. Output delayed exactly one native
10ms block: callers must preserve source timestamp and scaling provenance.
"""
import ctypes as C
import numpy as np
from speex_echo_local import RATE,FRAME
class LinkedResidual:
    delay_samples=FRAME
    def __init__(self,echo,*,echo_suppress=-30,echo_suppress_active=-6):
        self.echo=echo;self.lib=echo.lib;self.frame=echo.frame;self.pre=None;self.previous_scale=1.
        p=C.POINTER(C.c_int16);self.lib.speex_preprocess_state_init.argtypes=[C.c_int,C.c_int];self.lib.speex_preprocess_state_init.restype=C.c_void_p
        self.lib.speex_preprocess_state_destroy.argtypes=[C.c_void_p];self.lib.speex_preprocess_ctl.argtypes=[C.c_void_p,C.c_int,C.c_void_p];self.lib.speex_preprocess_ctl.restype=C.c_int
        self.lib.speex_preprocess_run.argtypes=[C.c_void_p,p];self.lib.speex_preprocess_run.restype=C.c_int
        self.pre=self.lib.speex_preprocess_state_init(self.frame,RATE)
        if not self.pre:raise RuntimeError('residual state init')
        try:
            for key,value in [(0,1),(2,0),(18,0),(20,echo_suppress),(22,echo_suppress_active)]:
                v=C.c_int(value)
                if self.lib.speex_preprocess_ctl(self.pre,key,C.byref(v))!=0:raise RuntimeError('residual setting')
            if self.lib.speex_preprocess_ctl(self.pre,24,C.c_void_p(echo.state))!=0:raise RuntimeError('native echo state link')
        except Exception:self.close();raise
    def process(self,near,refs):
        # Same reversible common integer conditioning as deployed base AEC.
        a=np.asarray(near,dtype=np.int16);b=np.asarray(refs,dtype=np.int16)
        peak=max(1,int(np.max(abs(a.astype(np.int32)))),int(np.max(abs(b.astype(np.int32)))));scale=max(1.,min(8.,30000./peak))
        x=np.rint(a.astype(np.float32)*scale).astype(np.int16);y=np.rint(b.astype(np.float32)*scale).astype(np.int16);out=np.empty_like(a);p=C.POINTER(C.c_int16)
        for i in range(0,len(a),self.frame):
            q=np.ascontiguousarray(self.echo.process(x[i:i+self.frame],y[i:i+self.frame]),dtype=np.int16)
            self.lib.speex_preprocess_run(self.pre,q.ctypes.data_as(p))
            # Delayed output belongs to preceding native block's scale, not
            # the next block's headroom setting at a high-level transient.
            out[i:i+self.frame]=np.clip(np.rint(q.astype(np.float32)/self.previous_scale),-32768,32767).astype(np.int16)
            self.previous_scale=scale
        return out
    def close(self):
        if self.pre:self.lib.speex_preprocess_state_destroy(self.pre);self.pre=None
        self.echo.close()
