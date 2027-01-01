"""Staged independent multiband alignment for Mac playback reference.
No device, network or audio capture on import. Keep Rain estimator unchanged.
"""
import numpy as np
import queue,threading
from scipy import signal,ndimage
from aec_realtime import FRAME,RATE
from aec_multireference_candidate import Alignment

class BandLag:
    def __init__(self):
        self.filters=[signal.butter(2,[lo,hi],btype="bandpass",fs=RATE,output="sos")
                      for lo,hi in [(400,1000),(1000,2200),(2200,3300)]]
    def score(self,far,near,expected=None):
        # At 8 kHz all three passbands remain below Nyquist. The metric
        # deliberately ignores opposite reflection/phase signs across bands.
        filtered=[];coefs=[]
        for sos in self.filters:
            a=signal.sosfilt(sos,far.astype(np.float32)/32768)
            b=signal.sosfilt(sos,near.astype(np.float32)/32768)
            aa=a[::2];bb=b[::2];n=len(bb)
            if len(aa)<n or n<100:return None
            if np.sqrt(np.mean(bb*bb))<.00025 or np.sqrt(np.mean(aa*aa))<.00025:
                continue
            corr=signal.correlate(aa,bb,mode="valid",method="fft")
            energy=np.sqrt(np.maximum(signal.fftconvolve(aa*aa,np.ones(n),mode="valid"),0)*np.sum(bb*bb)+1e-12)
            c=np.clip(np.abs(corr/energy),0,1)
            # Adjacent samples account for differing phase delay within bands.
            coefs.append(ndimage.maximum_filter1d(c,size=5))
            filtered.append((a,b))
        if len(coefs)<2:return None
        bands=np.stack(coefs)
        aggregate=np.sqrt(np.mean(bands*bands,axis=0))
        def choice(lo,hi):
            if hi<=lo:return None
            i=lo+int(np.argmax(aggregate[lo:hi]));s=float(aggregate[i])
            good=int(np.sum(bands[:,i]>=.24))
            return i,s,good
        best=choice(0,len(aggregate))
        if best is None:return None
        idx,score,good=best
        local=None
        if expected is not None:
            ex=round(expected/2);radius=int(.15*RATE/2)
            local=choice(max(0,ex-radius),min(len(aggregate),ex+radius+1))
        # Trust the current path on repeated patterns unless a clearly stronger
        # global solution exists. During acquisition require unique match.
        if local and local[1]>=.31 and local[2]>=2 and score-local[1]<.10:
            idx,score,good=local
            constrained=True
        else:constrained=False
        if score<.31 or good<2:return None
        outside=aggregate.copy();guard=int(.02*RATE/2);outside[max(0,idx-guard):min(len(outside),idx+guard+1)]=0
        runner=float(np.max(outside)) if len(outside) else 0.
        if not constrained and runner>score*.78 and score-runner<.08:return None
        # Refine in original sample positions. Different bands can have
        # opposite phase; normalized squared correlations remain comparable.
        fine=[]
        for j in range(max(0,idx*2-10),min(len(far)-len(near),idx*2+10)+1):
            v=[]
            for a,b in filtered:
                aa=a[j:j+len(b)]
                denom=float(np.linalg.norm(aa)*np.linalg.norm(b))+1e-12
                v.append(abs(float(np.dot(aa,b)))/denom)
            fine.append((float(np.sqrt(np.mean(np.square(v)))),j))
        if not fine:return None
        _,lag=max(fine)
        return {"lag":lag,"score":score,"bands":tuple(float(v) for v in bands[:,idx]),"runner":runner,"constrained":constrained}

class MultibandAlignment(Alignment):
    """Use full-scan unique acquisition and bounded tracking.
    Keep raw near input, not prior filtered output; resets affect only this
    render source when confirmed offset changes materially.
    """
    def __init__(self,ref):
        self.band_lag=BandLag();self.band_scores=[];self.runner=0.;self.last_match=0
        self._epoch=0;self._jobs=queue.Queue(maxsize=1);self._results=queue.Queue(maxsize=1)
        self._busy=False;self._closed=threading.Event()
        super().__init__(ref)
        self._thread=threading.Thread(target=self._worker,daemon=True,name="mac-echo-band-alignment");self._thread.start()
    def reset_capture(self):
        super().reset_capture()
        self._epoch+=1
        self.band_scores=[];self.runner=0.;self.last_match=0
    def _worker(self):
        while not self._closed.is_set():
            try:job=self._jobs.get(timeout=.5)
            except queue.Empty:continue
            epoch,gen,start,nstart,count,far,near,expected=job
            try:match=self.band_lag.score(far,near,expected)
            except Exception:match=None
            if self._closed.is_set():return
            self._results.put((epoch,gen,start,nstart,count,match))
    def _apply(self,result):
        epoch,gen,start,nstart,count,match=result
        if epoch!=self._epoch or gen!=self.generation or gen!=self.ref.generation or self.count-count>2*RATE:return
        if match is None:
            self.correlation=0.;return
        self.correlation=match["score"];self.band_scores=list(match["bands"]);self.runner=match["runner"]
        offset=start+match["lag"]-nstart
        if self.candidate is None or abs(offset-self.candidate)>int(.015*RATE):
            self.candidate=offset;self.confirmed=1;return
        self.candidate=round((self.candidate+offset)/2);self.confirmed+=1
        self.last_estimate=count;self.last_match=count
        if self.offset is None and self.confirmed>=2:self.offset=self.candidate
        elif self.offset is not None and self.confirmed>=3 and abs(self.candidate-self.offset)>int(.03*RATE):
            self.offset=self.candidate;self.confirmed=0
    def _estimate(self):
        if len(self.mics)<12:return
        # The capture thread only snapshots/copies bounded audio and applies
        # completed estimates, never executes filters, FFTs, or search here.
        gen,start,stop,far,stamp=self.ref.snapshot(int(4.5*RATE))
        if gen!=self.generation:
            self.generation=gen;self.offset=self.candidate=None;self.confirmed=0;self.last_match=0
            self._epoch+=1
        try:
            result=self._results.get_nowait();self._busy=False;self._apply(result)
        except queue.Empty:pass
        if self._busy or len(far)<2*RATE or self._closed.is_set():return
        near=np.concatenate(list(self.mics))[-12000:];nstart=self.count-len(near)
        expected=None if self.offset is None else nstart+self.offset-start
        self._jobs.put_nowait((self._epoch,gen,start,nstart,self.count,far,near,expected));self._busy=True
    def close(self):
        self._closed.set()
        super().close()
    def prepare(self,near):
        f,info=super().prepare(near)
        info.update(alignmentMethod="multiband-v1",bandCorrelations=[round(x,3) for x in self.band_scores],
                    competingPeak=round(self.runner,3),lastMatchAgeMs=(self.count-self.last_match)*1000//RATE if self.last_match else None)
        return f,info
