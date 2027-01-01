"""Official GTCRN streaming ONNX numeric speech-level shadow. No capture or output.
512-sample sqrt-Hann / 256-sample hop per upstream streaming export at 16kHz.
One previous hop, one explicit overlap-add, 3 recurrent caches, no future frame.
"""
import math,time
import numpy as np
import onnxruntime as ort
N=512;H=256;RATE=16000
CACHE={"conv_cache":(2,1,16,16,33),"tra_cache":(2,3,1,1,16),"inter_cache":(2,1,33,16)}
class StreamingGTCRN:
    def __init__(self,path=None,*,identity=False,session=None):
        self.identity=identity
        if session is None and not identity:
            s=ort.SessionOptions();s.intra_op_num_threads=s.inter_op_num_threads=1
            session=ort.InferenceSession(str(path),s,providers=["CPUExecutionProvider"])
        self.session=session
        if not identity:
            expected={"mix":(1,257,1,2),**CACHE}
            actual={x.name:tuple(x.shape) for x in session.get_inputs()}
            if actual!=expected:raise ValueError("unexpected exact streaming ONNX contract")
        self.window=np.sqrt(.5-.5*np.cos(2*np.pi*np.arange(N)/N)).astype(np.float32)
        self.reset()
    def reset(self):
        self.cache={k:np.zeros(shape,dtype=np.float32) for k,shape in CACHE.items()}
        self.previous=np.zeros(H,dtype=np.float32);self.tail=np.zeros(H,dtype=np.float32)
    def process(self,hop):
        x=np.asarray(hop,dtype=np.float32)
        if x.shape!=(H,) or not np.all(np.isfinite(x)):raise ValueError("exact finite 16ms hop required")
        a=np.r_[self.previous,x];self.previous=x.copy()
        spec=np.fft.rfft(a*self.window)
        inp=np.stack((spec.real,spec.imag),axis=-1).astype(np.float32)[None,:,None,:]
        if self.identity:out=inp
        else:
            out,*states=self.session.run(None,{"mix":inp,**self.cache})
            self.cache=dict(zip(CACHE,states))
        z=out[0,:,0,0]+1j*out[0,:,0,1]
        frame=np.fft.irfft(z,n=N)*self.window
        y=(self.tail+frame[:H]).astype(np.float32);self.tail=frame[H:].astype(np.float32)
        return y
    def aligned(self,x):
        # For offline numeric analysis only. A real streaming consumer receives
        # a one-hop delayed output with explicit timestamp; no retrospective de-delay.
        self.reset();a=np.asarray(x,dtype=np.float32);n=len(a);pad=(-n)%H
        a=np.pad(a,(0,pad+H));outputs=[];cost=[]
        for i in range(0,len(a),H):
            st=time.perf_counter();outputs.append(self.process(a[i:i+H]));cost.append((time.perf_counter()-st)*1000)
        return np.concatenate(outputs)[H:H+n],cost
def test_identity():
    rng=np.random.default_rng(77);x=rng.normal(0,.2,16001).astype(np.float32)
    y,cost=StreamingGTCRN(identity=True).aligned(x)
    err=float(np.max(np.abs(y-x)))
    assert len(y)==len(x) and err<1e-6
    return {"identityMaxAbsError":err,"algorithmicHopDelayMs":H/RATE*1000,"analysisWindowMs":N/RATE*1000}
