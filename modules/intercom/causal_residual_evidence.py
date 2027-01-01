"""Shared processed-pink evidence only: exact causal reference history, no new capture.
Reference lead is the existing adaptive-filter lead, not an assumed room delay.
No PCM output suppression here; the existing gain/VAD consumes evidence.
"""
import numpy as np
from collections import deque
class CausalResidualEvidence:
    def __init__(self,rate=16000,frame=1280):
        self.rate=rate;self.frame=frame;self.history={};self.playback={};self.risk=deque(maxlen=32);self.recent=deque(maxlen=5);self.near_run=0;self.playback_signature=None
    def reset(self):self.history.clear();self.playback.clear();self.risk.clear();self.recent.clear();self.near_run=0;self.playback_signature=None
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

    def observe_playback(self,sources,at):
        """Existing verified physical source modes, including pre-alignment activity.
        Retain playback evidence until same generation reports verified quiet.
        """
        current={};levels=[]
        for k,s in sources.items():
            gen=s.get("referenceGeneration");mode=s.get("mode")
            latest=max(float(s.get("referenceLatestRms") or 0),float(s.get("referenceRms") or 0))
            verified=s.get("referenceVerified") is True
            old=self.playback.get(k)
            was=old is not None and old[0]==gen
            if mode=="inactive":continue
            if verified and latest>8:
                level=max(latest,old[1]*.85) if was else latest;current[k]=(gen,level);levels.append(level)
            elif was and not (verified and mode=="silent-reference"):
                level=old[1];current[k]=(gen,level);levels.append(level)
        self.playback=current
        sig=tuple(sorted((k,v[0]) for k,v in current.items()))
        if sig!=self.playback_signature:
            self.risk.clear();self.recent.clear();self.near_run=0
            self.playback_signature=sig
        return {"farActive":bool(current),"playbackRecent":bool(current),
                "farRiskRms":float(np.sqrt(sum(v*v for v in levels)))}

    def condition_gain(self,ev,playback):
        """Independent-near evidence for gain ONLY, no PCM/VAD suppression."""
        ev=dict(ev);ev.update(playback)
        if not playback["farActive"]:
            self.risk.clear();self.recent.clear();self.near_run=0
            ev.update(coherentFraction=0.,coherentRms=0.,independentConfirmed=False)
            return ev
        corr=max(0.,min(1.,float(ev.get("correlation") or 0)))
        pink=float(ev.get("pinkRms") or 0.)
        independent=float(ev.get("independentRms") or 0.)
        tested=int(ev.get("sources") or 0)>0
        self.recent.append(corr*corr if tested else 0.)
        fraction=max(self.recent,default=0.)
        coherent=pink*np.sqrt(fraction)
        far=max(12.,float(playback["farRiskRms"]))
        risk=max(12.,far*float(np.quantile(self.risk,.85))) if len(self.risk)>=4 else None
        plausible=bool(tested and risk is not None and fraction<.20
                       and independent>max(24.,2.5*coherent,2.5*risk))
        self.near_run=self.near_run+1 if plausible else 0
        confirmed=self.near_run>=2
        if tested and pink>0 and not plausible:self.risk.append(pink/far)
        ev.update(coherentFraction=float(fraction),coherentRms=float(coherent),
                  echoRiskRms=risk,independentConfirmed=confirmed)
        return ev