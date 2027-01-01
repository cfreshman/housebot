"""Adapter at existing BrowserFastEngine.sink and PC wake graph; no I/O.
Only the selected, independently AEC-verified block may reach existing wake/ASR.
Source identities from the enrolled registry, not packet-provided authorization.
"""
from collections import deque
from dataclasses import dataclass,replace
import math,time,threading
import numpy as np
from selector import Selector,Evidence

@dataclass(frozen=True)
class Timing:
    source:str
    epoch:str
    generation:int
    first:int
    count:int
    received_ms:float
    capture_mono_ms:float|None
    # Separate measured end-to-end bound, not inferred from arrival jitter.
    latency_bound_ms:float|None
    alignment_uncertainty_ms:float|None

class ReceiveJitter:
    def __init__(self,limit=256):self.rows=deque(maxlen=limit);self.last=None;self.gaps=0;self.duplicates=0
    def observe(self,t):
        old=self.last
        if old and (old.epoch,old.generation)==(t.epoch,t.generation):
            if t.first<old.first+old.count:
                self.duplicates+=1;return False
            if t.first>old.first+old.count:self.gaps+=1
            else:self.rows.append(abs((t.received_ms-old.received_ms)-old.count/16.))
        elif old:self.gaps+=1;self.rows.clear()
        self.last=t;return True
    def snapshot(self):
        return {'jitterP95Ms':float(np.quantile(self.rows,.95)) if self.rows else None,
                'gaps':self.gaps,'duplicates':self.duplicates,'sampleCount':len(self.rows)}

def clean_eligible(q):
    return q.get('mode') in ('cancelled','silent-reference') and q.get('referenceCoverage') in ('complete','rain-only') and not q.get('unavailableSources') and not q.get('missingPhysicalGroupRenderers') and not q.get('managedDigitalReferenceSources')

class SharedGraphProvider:
    def __init__(self,pc_source,registry,now=lambda:time.monotonic()*1000,max_latency_ms=200):
        self.pc=pc_source;self.registry=registry;self.now=now;self.limit=max_latency_ms
        self.selector=Selector(pc_source);self.latest={};self.timing={};self.last_output={};self.health={};self.queues={};self.drops={};self.lock=threading.RLock()
    def offer(self,t,pcm,q,*,vad,snr,reference_sources):
        with self.lock:
            # Registry is owner-approved capability snapshot; not inferred from packet.
            if not self.registry(t.source):return False
            if not isinstance(t.epoch,str) or not t.epoch or type(t.generation)!=int or type(t.first)!=int or t.first<0 or t.count!=1280 or len(pcm)!=1280 or pcm.dtype!=np.int16:return False
            if not math.isfinite(t.received_ms) or not 0<=vad<=1:return False
            if not self.timing.setdefault(t.source,ReceiveJitter()).observe(t):return False
            # No remote promotion without separately verified round-trip/clock and independently complete refs.
            remote=t.source!=self.pc
            latency_ok=not remote or (t.latency_bound_ms is not None and 0<=t.latency_bound_ms<=self.limit)
            ref_ok=clean_eligible(q) and set(reference_sources).issubset(q.get('sources',{}))
            row=(t,pcm.copy(),vad,snr,ref_ok,latency_ok)
            self.latest[t.source]=row
            queue=self.queues.setdefault(t.source,deque())
            if len(queue)>=3:
                queue.popleft();self.drops[t.source]=self.drops.get(t.source,0)+1
            queue.append(row)
            self.health[t.source]={'eligible':ref_ok and latency_ok,'receive':self.timing[t.source].snapshot(),'latencyBoundMs':t.latency_bound_ms,'queueDrops':self.drops.get(t.source,0)}
            return True
    def existing_browser_sink(self,frame,clean,quality,*,receipt,vad,snr,reference_sources,latency_bound_ms=None,alignment_uncertainty_ms=None):
        # Existing BrowserFastEngine frame is already resampled/echo processed.
        # first16 may be rational when resampling arbitrary native offsets: use
        # exact monotonic 16k counter relative to generation, not fabricated UTC.
        first=receipt['relativeFirst16']
        t=Timing(frame.source_id,frame.epoch,frame.capture_generation,first,len(clean),receipt['receivedMonotonicMs'],receipt.get('captureMonotonicMs'),latency_bound_ms,alignment_uncertainty_ms)
        return self.offer(t,clean,quality,vad=vad,snr=snr,reference_sources=reference_sources)
    def next_existing_graph_frame(self):
        with self.lock:
            now=self.now();rows=[]
            for source,queue in self.queues.items():
                while queue and now-queue[0][0].received_ms>240:
                    queue.popleft();self.drops[source]=self.drops.get(source,0)+1
                if not queue:continue
                t,pcm,vad,snr,ref_ok,latency_ok=queue[0]
                age=now-t.received_ms
                ident=(t.epoch,t.generation,t.first)
                # Availability includes exact fresh unconsumed frames; no repeat.
                available=0<=age<=240 and ident!=self.last_output.get(source) and latency_ok
                rows.append(Evidence(source,f'{t.epoch}/{t.generation}',available,ref_ok,vad,snr,float(np.mean(np.abs(pcm.astype(np.int32))>=32760)),age,t.alignment_uncertainty_ms))
            decision=self.selector.update(rows)
            if decision.source is None:return decision,None,None
            t,pcm,*_=self.queues[decision.source].popleft()
            prior=self.last_output.get(decision.source)
            # A real discontinuity in source-relative sample counters is explicit.
            if prior and (prior[:2]!=(t.epoch,t.generation) or prior[2]+t.count!=t.first):
                decision=replace(decision,transition='discontinuity',reason='output-sequence-gap')
            self.last_output[decision.source]=(t.epoch,t.generation,t.first)
            # Never mix different mic clocks. A crossfade suggestion is just a
            # boundary receipt until an actual exact common-time PCM buffer exists.
            return decision,t,pcm.copy()

