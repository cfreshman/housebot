"""Asynchronous, bounded reference-coherence metrics; not an audio output/filter."""
import collections,queue,threading,time
import numpy as np
from aec_reference_metrics_candidate import coherent_projection
def compensate_filter_leads(raw,clean,refs,leads):
    """The adaptive filter deliberately receives future reference samples so
    its causal taps can learn the physical acoustic path. Projection metrics
    must undo that exact per-channel lead, not compare mismatched STFT windows.
    """
    refs=np.asarray(refs);matrix=refs[:,None] if refs.ndim==1 else refs
    if len(leads)!=matrix.shape[1] or any(type(v) is not int or v<0 for v in leads):raise ValueError("exact reference lead identity missing")
    trim=max(leads,default=0)
    if len(raw)<=trim:return raw[:0],clean[:0],matrix[:0]
    aligned=np.column_stack([matrix[trim-lead:len(raw)-lead,i] for i,lead in enumerate(leads)])
    return raw[trim:],clean[trim:],aligned

class ReferenceProjectionMonitor:
 def __init__(self):
  self.frames=collections.deque(maxlen=50);self.key=None;self.serial=0;self.n=0;self.latest=None;self.closed=threading.Event();self.jobs=queue.Queue(maxsize=1);self.t=threading.Thread(target=self._run,daemon=True,name='aec-numeric-projection');self.t.start()
 def offer(self,raw,clean,refs,key):
  if self.closed.is_set():return None
  key=(self.serial,key)
  if key!=self.key:self.key=key;self.frames.clear();self.n=0;self.latest=None
  self.frames.append((np.asarray(raw,dtype=np.int16).copy(),np.asarray(clean,dtype=np.int16).copy(),np.asarray(refs,dtype=np.int16).copy()));self.n+=1
  if len(self.frames)==50 and self.n>=13:
   self.n=0
   if self.jobs.empty():
    try:self.jobs.put_nowait((key,list(self.frames)))
    except queue.Full:pass
  v=self.latest
  if v and v[0]==key:return {**v[2],'ageMs':round((time.monotonic()-v[1])*1000,1)}
  return None
 def _run(self):
  while not self.closed.is_set():
   try:key,frames=self.jobs.get(timeout=.25)
   except queue.Empty:continue
   try:
    a,b,c=map(np.concatenate,zip(*frames))
    # key=(serial,(selected_sources, per-source generation/offset/lead));
    # metric is not published if exact lead identity is unavailable.
    selected,sig=key[1];leads=tuple(v[2] for v in sig)
    a,b,c=compensate_filter_leads(a,b,c,leads);r=coherent_projection(a,b,c);r["leadCompensatedSamples"]=list(leads)
    self.latest=(key,time.monotonic(),r)
   except (ValueError,RuntimeError,TypeError,IndexError,np.linalg.LinAlgError):pass
 def gap(self):
  if self.key is not None:self.serial+=1;self.key=None;self.frames.clear();self.latest=None;self.n=0
 def close(self):self.closed.set();self.frames.clear();self.latest=None
if __name__=='__main__':
 rng=np.random.default_rng(9);x=(rng.normal(size=1280*60)*1000).astype(np.int16);v=(rng.normal(size=len(x))*500).astype(np.int16);raw=x+v;clean=(x*.1+v).astype(np.int16);s=ReferenceProjectionMonitor();t=[]
 for i in range(0,len(x),1280):
  t0=time.perf_counter();s.offer(raw[i:i+1280],clean[i:i+1280],np.column_stack([x[i:i+1280],x[i:i+1280]]),('fixture',));t.append((time.perf_counter()-t0)*1000)
 for i in range(100):
  if s.latest:break
  time.sleep(.05)
 assert s.latest and s.latest[2]['referenceProjectedReductionDb']>8,s.latest;print('projection',s.latest[2], 'offer p95ms',round(float(np.quantile(t,.95)),3));s.close()

