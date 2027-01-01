"""Shared processed-pink evidence only: exact causal reference history, no new capture.
Reference lead is the existing adaptive-filter lead, not an assumed room delay.
No PCM output suppression here; the existing gain/VAD consumes evidence.
"""
import numpy as np
class CausalResidualEvidence:
    def __init__(self,rate=16000,frame=1280):
        self.rate=rate;self.frame=frame;self.history={}
    def reset(self):self.history.clear()
    def offer(self,pink,refs,sources,at):
        x=np.asarray(pink,dtype=np.float64);x=x-x.mean();power=float(np.dot(x,x))
        if len(x)!=self.frame:raise ValueError("exact frame")
        best=0.;tested=0;new={}
        for k,f in refs.items():
            s=sources.get(k,{})
            lead=s.get("leadSamples");sig=(s.get("referenceGeneration"),s.get("offset"),lead)
            if not s.get("referenceVerified") or not isinstance(lead,int) or lead<0 or lead>self.rate or s.get("mode")!="aligned":continue
            f=np.asarray(f,dtype=np.float64)
            if f.shape!=x.shape:continue
            old=self.history.get(k);cont=old is not None and old[0]==sig and abs(at-old[1]-1000*self.frame/self.rate)<35
            past=old[2] if cont else np.empty(0)
            z=np.concatenate((past,f));new[k]=(sig,at,z[-(lead+self.frame+int(.04*self.rate)):].copy())
            # The filter has a positive lead by construction; match the residual
            # against the corresponding *earlier* physical reference history.
            # Search a short +/-20 ms around the existing measured alignment,
            # not arbitrary future frames or unrelated sources.
            span=int(.02*self.rate);end=len(z)-lead;start=end-self.frame
            lo=max(0,start-span);hi=min(len(z)-self.frame,start+span)
            if not cont or hi<lo or power<1:continue
            seg=z[lo:hi+self.frame]
            dots=np.correlate(seg,x,mode="valid")
            cs=np.r_[0.,np.cumsum(seg)];cs2=np.r_[0.,np.cumsum(seg*seg)]
            ns=cs[self.frame:]-cs[:-self.frame];n2=cs2[self.frame:]-cs2[:-self.frame]-ns*ns/self.frame
            good=n2>1
            if not np.any(good):continue
            score=np.max(np.abs(dots[good])/np.sqrt(power*n2[good]));best=max(best,float(np.clip(score,0,1)));tested+=1
        self.history=new
        rms=np.sqrt(power/max(1,len(x)))
        independent=rms*np.sqrt(max(0,1-best*best))
        # Conservative strong evidence only, not an inference of silence. A
        # separately present near-end voice may clear the condition.
        return {"correlation":round(best,5),"independentRms":float(independent),"pinkRms":float(rms),"sources":tested,"coherentOnly":bool(tested and best>=.90)}
