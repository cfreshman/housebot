"""Real pinned external model benchmark on explicitly supplied local speech WAV.
No audio capture, playback, remote download or audio output files. Not run by neutral tests.
"""
import argparse,json,time,wave
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"modules/intercom"))
import numpy as np
from reuse_streaming_enhancer import OfficialModel,CenteredPCMStream,RATE,CALL_FRAME,ReuseProvider,STARTUP_TIMEOUT,StaticCudaGraphModel

def wav(path,seconds):
 with wave.open(path,'rb') as f:
  if (f.getnchannels(),f.getsampwidth(),f.getframerate())!=(1,2,RATE):raise ValueError('Use local mono 16k PCM16 speech fixture')
  return np.frombuffer(f.readframes(int(seconds*RATE)),dtype='<i2').copy()
def stats(values):return dict(p50=round(float(np.percentile(values,50)),3),p95=round(float(np.percentile(values,95)),3),maximum=round(float(max(values)),3),count=len(values))
def sisdr(est,ref):
 x=np.asarray(est,dtype=np.float64);r=np.asarray(ref,dtype=np.float64);x-=x.mean();r-=r.mean();s=r*np.dot(x,r)/(np.dot(r,r)+1e-12);return float(10*np.log10((np.dot(s,s)+1e-12)/(np.dot(x-s,x-s)+1e-12)))
p=argparse.ArgumentParser();p.add_argument('--snapshot');p.add_argument('--speech',required=True);p.add_argument('--clean-reference');p.add_argument('--layers',type=int,default=3);p.add_argument('--lookahead',type=int,default=0);p.add_argument('--seconds',type=float,default=10);p.add_argument('--ipc',action='store_true');p.add_argument('--graph',action='store_true');p.add_argument('--offline-parity',action='store_true',help='separate official offline reference, not timed real-time');a=p.parse_args();assert not (a.ipc and a.offline_parity);x=wav(a.speech,a.seconds);n=(len(x)//CALL_FRAME)*CALL_FRAME;x=x[:n];assert n>=RATE,'At least one second of speech';frame_times=[];chunks=[];miss=0;output=[]
if a.ipc:
 provider=ReuseProvider();until=time.monotonic()+STARTUP_TIMEOUT+5
 while not provider.ready and not provider.failed and time.monotonic()<until:time.sleep(.02)
 if not provider.acquire():provider.close();raise RuntimeError('Configured official external worker unavailable')
 proc=provider.process;delay=provider.delay_samples;buffer=provider.buffer_samples;close=provider.close
else:
 if not a.snapshot:raise ValueError('Pinned local snapshot path required')
 class Timed:
  def __init__(self):
   self.model=OfficialModel(a.snapshot,a.layers,a.lookahead)
   if a.graph:
    assert a.lookahead==0 and not a.offline_parity
    self.model=StaticCudaGraphModel(self.model)
  def reset(self):self.model.reset()
  def __call__(self,mag,phase):
   t=time.perf_counter();m,p=self.model(mag,phase);frame_times.append((time.perf_counter()-t)*1000);return m,p
 stream=CenteredPCMStream(Timed(),a.lookahead);stream(np.zeros(CALL_FRAME*2,np.int16));stream.reset();frame_times.clear();proc=stream;delay=stream.delay_samples;buffer=stream.buffer_samples;close=lambda:None
try:
 next_due=time.perf_counter()
 for i in range(0,n,CALL_FRAME):
  now=time.perf_counter()
  if next_due>now:time.sleep(next_due-now)
  t=time.perf_counter();output.append(proc(x[i:i+CALL_FRAME]));cost=(time.perf_counter()-t)*1000;chunks.append(cost)
  next_due+=CALL_FRAME/RATE;miss+=int(time.perf_counter()>next_due)
finally:close()
y=np.concatenate(output);result={'actualModel':'NVIDIA Real-time RE-USE','mode':'actual local PCM worker' if a.ipc else 'official model + streaming transform','sampleLatticeDelayMs':delay*1000/RATE,'minimumInputBufferMs':buffer*1000/RATE,'pcmSamples':n,'deadlineMisses80ms':miss,'chunk80ms':stats(chunks),'frame20ms':stats(frame_times) if frame_times else None,'outputRms':float(np.sqrt(np.mean(y[delay:].astype(float)**2)))}
if a.clean_reference:
 ref=wav(a.clean_reference,a.seconds);length=min(len(ref),n-delay);result['inputSISDR']=sisdr(x[:length],ref[:length]);result['enhancedSISDR']=sisdr(y[delay:delay+length],ref[:length])
else:result['quality']='No matched clean reference; timing/output sanity only, no quality claim.'
if a.offline_parity:
 from models.stfts import mag_phase_stft,mag_phase_istft
 b=stream.model.model;t=b.torch;audio=t.from_numpy(x.astype(np.float32)/32768.).unsqueeze(0).to(b.device)
 with t.inference_mode():
  m,phase,_=mag_phase_stft(audio,n_fft=640,hop_size=320,win_size=640,compress_factor='relu_log1p',center=True,addeps=False)
  m,phase,_=b.offline_model(m,phase,a.layers,a.lookahead);linear=t.expm1(t.relu(m));guard=(t.sum(linear==0,dim=1)/linear.shape[1])>.5;m=m.masked_fill(guard.unsqueeze(1),0)
  ref=mag_phase_istft(m,phase,640,320,640,'relu_log1p').detach().cpu().numpy().reshape(-1)
 length=min(len(ref),n-delay);online=y[delay:delay+length].astype(float)/32768.;ref=np.clip(ref[:length],-1.,32767./32768);edge=1280;assert length>2*edge
 difference=online[edge:-edge]-ref[edge:-edge];result['officialOfflineParity']={'interiorSamples':len(difference),'rmsDifference':float(np.sqrt(np.mean(difference**2))),'maxAbsDifference':float(np.max(np.abs(difference))),'timingExcluded':True}

print(json.dumps(result,indent=2))
