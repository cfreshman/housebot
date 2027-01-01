"""Multiple possible acoustic paths from one physical reference.
Numeric-only correlation and repeated-mode tracking, not filter mutation.
Never label earliest observed peak as direct emission without separate evidence.
"""
import numpy as np
from scipy import signal,ndimage
from collections import deque
from statistics import median
RATE=16000
class MultiPathBandLag:
    def __init__(self,rate=RATE):
        self.rate=rate;self.filters=[signal.butter(2,[lo,hi],btype="bandpass",fs=rate,output="sos") for lo,hi in [(400,1000),(1000,2200),(2200,3300)]]
    def candidates(self,far,near,prior_windows=()):
        fs=self.rate;coefs=[];filtered=[]
        for sos in self.filters:
            a=signal.sosfilt(sos,np.asarray(far,dtype=float));b=signal.sosfilt(sos,np.asarray(near,dtype=float))
            aa=a[::2];bb=b[::2];n=len(bb)
            if len(aa)<n or n<100:return []
            if np.sqrt(np.mean(aa*aa))<1e-8 or np.sqrt(np.mean(bb*bb))<1e-8:continue
            c=signal.correlate(aa,bb,mode="valid",method="fft")
            prefix=np.r_[0.,np.cumsum(aa*aa)];e=np.maximum(0,prefix[n:]-prefix[:-n]);floor=max(1e-20,float(np.max(e))*1e-10)
            z=np.divide(abs(c),np.sqrt(np.maximum(e*np.dot(bb,bb),1e-20)),out=np.zeros_like(c),where=e>floor)
            coefs.append(ndimage.maximum_filter1d(np.clip(z,0,1),size=5));filtered.append((a,b))
        if len(coefs)<2:return []
        bands=np.stack(coefs);score=np.sqrt(np.mean(bands*bands,axis=0));peaks=list(signal.find_peaks(score,distance=max(1,int(.004*fs/2)))[0])
        peaks += [int(np.argmax(score))]
        # Priors only nominate local windows; global competing peaks always remain.
        for lo,hi in prior_windows:
            lo=max(0,int(lo/2));hi=min(len(score),int(hi/2)+1)
            if hi>lo:peaks.append(lo+int(np.argmax(score[lo:hi])))
        out=[]
        for i in sorted(set(peaks),key=lambda i:score[i],reverse=True):
            if score[i]<.24:break
            if np.sum(bands[:,i]>=.24)<2:continue
            if any(abs(i*2-r["lag"])<.004*fs for r in out):continue
            fine=[]
            for j in range(max(0,i*2-10),min(len(far)-len(near),i*2+10)+1):
                v=[abs(float(np.dot(a[j:j+len(b)],b)))/(np.linalg.norm(a[j:j+len(b)])*np.linalg.norm(b)+1e-12) for a,b in filtered]
                fine.append((float(np.sqrt(np.mean(np.square(v)))),j))
            if not fine:continue
            refined,lag=max(fine)
            out.append({"lag":lag,"score":round(float(score[i]),4),"refinedScore":round(refined,4),"bandScores":[round(float(v),4)for v in bands[:,i]],"nearStoredPrior":any(lo<=lag<=hi for lo,hi in prior_windows)})
            if len(out)>=8:break
        return out

def prior_windows(priors,near_start_utc_ms,reference_start_utc_ms,rate=RATE):
    # Each measured delay nominates a search window, not an alignment assignment.
    out=[]
    for p in priors:
        if not p.get("verifiedForSearchPrior") or not 0<p.get("uncertaintyMs",0)<=15:continue
        center=(near_start_utc_ms-reference_start_utc_ms-p["delayMs"])*rate/1000
        rad=(p["uncertaintyMs"]+3)*rate/1000
        out.append((round(center-rad),round(center+rad)))
    return out

class PeakTracks:
    def __init__(self,rate=RATE):self.rate=rate;self.epoch=None;self.rows=deque(maxlen=12)
    def observe(self,source_generation,window_id,reference_start_utc_ms,near_start_utc_ms,candidates):
        if source_generation!=self.epoch:self.epoch=source_generation;self.rows.clear()
        if self.rows and window_id==self.rows[-1][0]:return []
        delays=[(near_start_utc_ms-reference_start_utc_ms-c["lag"]*1000/self.rate,c["score"]) for c in candidates if c["score"]>=.31]
        self.rows.append((window_id,delays));clusters=[]
        for d,s in delays:
            vals=[]
            for _,row in self.rows:
                matches=[(x,y) for x,y in row if abs(x-d)<=3]
                if matches:vals.append(max(matches,key=lambda a:a[1]))
            if len(vals)<3:continue
            med=median(x for x,y in vals);spread=max(abs(x-med)for x,y in vals)
            if spread>3 or any(abs(med-c["delayMs"])<4 for c in clusters):continue
            clusters.append({"delayMs":med,"spreadMs":spread,"matches":len(vals),"medianScore":median(y for x,y in vals),"generation":source_generation,"kind":"observed-correlation-peak; physical path identity unconfirmed"})
        return sorted(clusters,key=lambda a:(-a["matches"],-a["medianScore"]))
if __name__=="__main__":
    rng=np.random.default_rng(21);x=rng.normal(size=80000);near=x[32000:44000]*.8+x[31520:43520]*.58+rng.normal(size=12000)*.1
    p=MultiPathBandLag().candidates(x,near,[(31400,31640),(31900,32100)])
    assert any(abs(a["lag"]-32000)<10 for a in p) and any(abs(a["lag"]-31520)<10 for a in p),p
    q=PeakTracks()
    for i in range(4):tracks=q.observe(1,i,0,2300,p)
    assert len(tracks)>=2,tracks
    assert not q.observe(2,5,0,2300,p)
    assert len(prior_windows([{"delayMs":267.19,"uncertaintyMs":12,"verifiedForSearchPrior":True},{"delayMs":279.7,"uncertaintyMs":10.8,"verifiedForSearchPrior":True}],2300,0))==2
    print("two distinct delayed peaks, repeated tracking, generation reset, both priors tested; no capture/filter")
