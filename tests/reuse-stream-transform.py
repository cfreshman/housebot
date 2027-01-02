import os,time
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"modules/intercom"))
import numpy as np
from reuse_streaming_enhancer import CenteredPCMStream,HOP,CALL_FRAME,ReuseProvider
class IdentitySpectra:
 def __init__(self,ahead):self.ahead=ahead;self.reset()
 def reset(self):self.q=[];self.calls=[]
 def __call__(self,mag,phase):
  assert mag.shape==phase.shape and mag.shape[0]==321
  self.calls.append(mag.shape[1]);self.q += [(mag[:,i].copy(),phase[:,i].copy()) for i in range(mag.shape[1])]
  assert len(self.q)==self.ahead+1
  return self.q.pop(0)
# Deterministic generated wideband noise/impulse only, not speech or model evidence.
rng=np.random.default_rng(721);x=rng.integers(-12000,12000,size=CALL_FRAME*80,dtype=np.int16);x[312:318]=[0,0,16000,0,0,0]
for a in (0,1,2):
 m=IdentitySpectra(a);s=CenteredPCMStream(m,a);times=[];y=[]
 for i in range(0,len(x),CALL_FRAME):
  t=time.perf_counter();y.append(s(x[i:i+CALL_FRAME]));times.append((time.perf_counter()-t)*1000)
 y=np.concatenate(y);d=s.delay_samples;assert np.all(y[:d]==0);err=np.abs(y[d:].astype(np.int32)-x[:-d].astype(np.int32));assert err.max()<=1,(a,err.max());assert m.calls[0]==a+1 and set(m.calls[1:])=={1}
 print('identity-only',a,'delay samples',d,'minimum input buffer',s.buffer_samples,'max PCM quantization error',int(err.max()),'80ms chunk transform p50/p95 ms',np.percentile(times,[50,95]).round(3).tolist())
 s.reset();split=np.concatenate([s(x[i:i+HOP]) for i in range(0,len(x),HOP)]);assert np.array_equal(split,y)
 s.reset();assert np.array_equal(s(x[:CALL_FRAME]),y[:CALL_FRAME])
# Exact default absence: no runtime starts merely by importing the optional provider.
p=ReuseProvider(env={});assert p.proc is None and not p.acquire();p.close();assert p.proc is None
print('PASS generated spectral identity, call/packet partition invariance, reset, default no subprocess; NOT neural or quality benchmark')
