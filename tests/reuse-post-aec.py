import threading,time
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"modules/intercom"))
import numpy as np
import intercom_ambient_denoise_candidate as ambient
from selective_intercom_aec_candidate import SelectiveIntercomAEC,Call,FRAME
from intercom_host_pcm_lane_integrated_candidate import IntercomHostLane,Admission
class Delayed:
 def __init__(self,*a):self.tail=np.zeros(160,np.int16);self.delay_samples=160;self.provider='speex';self.applied=True
 def __call__(self,x):a=np.concatenate((self.tail,x));self.tail=a[len(x):].copy();return a[:len(x)]
 def close(self):pass
class FailingReuse:
 delay_samples=320;buffer_samples=640
 def __init__(self):self.tail=np.zeros(320,np.int16);self.calls=0;self.released=False
 def process(self,x):
  self.calls+=1
  if self.calls>2:raise RuntimeError('generated deadline miss')
  a=np.concatenate((self.tail,x));self.tail=a[len(x):].copy();return a[:len(x)]
 def release(self):self.released=True
ambient.AmbientDenoiser=Delayed
f=FailingReuse();d=ambient.AlignedReuseDenoiser(f);x=np.arange(FRAME*4,dtype=np.int16);y=np.concatenate([d(x[i:i+FRAME]) for i in range(0,len(x),FRAME)]);assert np.array_equal(y[320:],x[:-320]);assert d.provider=='speex';d.close();assert f.released
class GeneratedEnhancer:
 provider='generated-fixture';delay_samples=320;buffer_samples=640;applied=True
 def __call__(self,x):return x.copy()
 def close(self):pass
class GeneratedFactory:
 def __call__(self):return GeneratedEnhancer()
 def close(self):pass
ambient.AmbientDenoiseFactory=GeneratedFactory
# Exact call-only post-AEC function retains admission and optional enhancement semantics.
a=SelectiveIntercomAEC(denoiser_factory=GeneratedFactory());raw=np.full(FRAME,1000,dtype=np.int16);call=Call('generated','mic',True,True,'host');out,q=a.process(raw,call,'call-only',{},[],1,0,denoise=True);assert q['mode']=='silent-reference' and q['denoiseProvider']=='generated-fixture' and q['denoiseDelaySamples']==320 and np.array_equal(out,raw);out,q=a.process(raw,Call('generated','mic',False,False,'host'),'call-only',{},[],1,0,denoise=True);assert out is None;a.close()
# Actual existing all-known accepted lane uses verified pink, not raw, then existing gain.
state=[Admission('generated',1,'mic',1,'all-known',True)];seen=[];event=threading.Event()
def publish(adm,pcm,quality):seen.append((adm,np.frombuffer(pcm,dtype=np.int16).copy(),quality));event.set()
lane=IntercomHostLane(lambda:state[0],lambda *a:({},[]),publish)
try:
 pink=np.full(FRAME,500,dtype=np.int16);gained=np.full(FRAME,1500,dtype=np.int16);q={'mode':'cancelled','referenceCoverage':'complete','cancelledSources':[]}
 assert lane.offer(raw,0,0,0,'mic',1,pink=pink,pink_gained=gained,pink_quality=q,gain_value=3.0);assert event.wait(2);assert np.all(seen[0][1]==1500) and seen[0][2]['denoiseProvider']=='generated-fixture';assert not lane.offer(raw,FRAME,0,0,'mic',2,pink=pink,pink_gained=gained,pink_quality=q)
 state[0]=None;assert not lane.offer(raw,FRAME,0,0,'mic',1,pink=pink,pink_gained=gained,pink_quality=q)
finally:lane.close()
print('PASS generated align/failover, actual post-AEC accepted call-only/all-known paths, verified pink and gain preserved, no real call or neural model')
