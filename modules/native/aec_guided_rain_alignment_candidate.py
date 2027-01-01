"""Native-timed guided acquisition using actual persistent numeric path hypotheses.
Worker-side full search plus tracked peaks. Stored priors nominate windows,
never directly choose a filter or subtract an unobserved signal.
"""
import json,math,os,queue,time
from pathlib import Path
import numpy as np
from aec_realtime import RATE, FRAME
from aec_multiband_candidate import MultibandAlignment,BandLag
from aec_multipath_search_candidate import MultiPathBandLag,PeakTracks,prior_windows
def native_reference_anchor(h,meta,gen,now_ms):
    """Map the exact reference sample index to host wall time. Freshness is
    measured against NOW, not a microphone sample queued earlier in capture.
    This is a monitor timestamp, not proof of physical emission/distance.
    """
    if meta.get("referenceAnchorGeneration")!=gen or not isinstance(meta.get("referenceEndRainNs"),int) or not isinstance(meta.get("referenceEndSampleIndex"),int):return None
    unc=meta.get("nativeClockUncertaintyMs")
    if not isinstance(unc,(int,float)) or not math.isfinite(unc) or unc<0:return None
    if abs(h["at"]-now_ms)>=1500:return None
    d=next(d for d in h["devices"] if d["id"]=="rain-speaker");clk=d["actual"]["clock"]
    clock_unc=clk.get("uncertaintyMs",999)
    if not clk.get("synced") or not isinstance(clock_unc,(int,float)) or not 0<=clock_unc<6 or not math.isfinite(clk["slope"]) or clk["slope"]<=0:return None
    local=meta["referenceEndRainNs"]/1e6;hub=clk["hub"]+(local-clk["local"])/clk["slope"]
    ref_end=h["at"]+hub-h["hubTimeMs"]
    # One capture block is a conservative timestamp/buffering uncertainty, not
    # a fixed acoustic delay. Native anchor and receiver clock errors are added.
    uncertainty=FRAME_TIME_MS+3*(unc+clock_unc)
    return (meta["referenceEndSampleIndex"],ref_end,uncertainty)
FRAME_TIME_MS=1000*FRAME/RATE

def implied_delay_ms(anchor,mic_end_ms,mic_count,offset):
    index,utc,_=anchor
    return mic_end_ms-utc+(index-mic_count-offset)*1000/RATE

def causal_offset(anchor,mic_end_ms,mic_count,offset):
    return offset is not None and implied_delay_ms(anchor,mic_end_ms,mic_count,offset)>=-anchor[2]

def causal_search_slice(far,start,anchor,frame_end_ms,history_samples=int(4.5*RATE)):
    index,utc,unc=anchor
    # A queued microphone block must search the reference around ITS capture
    # time, not the newest network samples. Keep bounded original FFT budget.
    stop=max(start,min(start+len(far),math.floor(index+(frame_end_ms+unc-utc)*RATE/1000)))
    begin=max(start,stop-history_samples)
    return far[begin-start:stop-start],begin

class GuidedRainAlignment(MultibandAlignment):
    def __init__(self,ref):
        self.frame_end_ms=None;self.guided_peaks=[];self.guided_tracks=[];self.guided_prior_count=0;self.guided_match_count=0
        self.fallback=BandLag();self.search=MultiPathBandLag();self.tracks=PeakTracks();self.priors=[];self.prior_checked=0.;self.group=Path(__file__).resolve().parent/"dot-linked-speakers"/"status.json"
        super().__init__(ref)
    def set_frame_time(self,ms):self.frame_end_ms=ms
    def _load(self):
        if time.monotonic()-self.prior_checked<10:return
        self.prior_checked=time.monotonic();root=Path(os.environ["LOCALAPPDATA"])/"OrbitLocal"/"original-aec-diagnostics";rows=[]
        try:rows.append(json.loads((root/"rain-passive-verified-search-prior.json").read_text(encoding="utf-8-sig")))
        except (OSError,ValueError):pass
        try:rows.append(json.loads((root/"verified-physical-path-delays.candidate.json").read_text(encoding="utf-8-sig"))["paths"]["rain"])
        except (OSError,ValueError,KeyError):pass
        self.priors=[p for p in rows if p.get("endpointUid")==self.ref.endpoint and p.get("verifiedForSearchPrior") and 0<p.get("uncertaintyMs",0)<=15 and time.time()*1000-p.get("observedUtcMs",p.get("persistedAt",0))<86400000]
    def _estimate(self):
        if len(self.mics)<12:return
        gen,start,stop,far,stamp=self.ref.snapshot(len(self.ref.data))
        if gen!=self.generation:
            self.generation=gen;self.offset=self.candidate=None;self.confirmed=0;self.last_match=0;self._epoch+=1
        try:
            result=self._results.get_nowait();self._busy=False;self._apply(result)
        except queue.Empty:pass
        if self._busy or len(far)<2*RATE or self._closed.is_set():return
        # Verified silence is steady path, not lost learning.
        if getattr(self.ref,"verified",False) and self.offset is not None and self.frame_end_ms is not None and abs(time.time()*1000-self.frame_end_ms)<4*FRAME_TIME_MS and np.max(abs(far[-2*RATE:].astype(np.int32)))<=12:return
        near=np.concatenate(list(self.mics))[-12000:];nstart=self.count-len(near);expected=None if self.offset is None else nstart+self.offset-start
        self._jobs.put_nowait((self._epoch,gen,start,nstart,self.count,far,near,(expected,self.frame_end_ms,self.ref.metadata())));self._busy=True
    def _worker(self):
        while not self._closed.is_set():
            try:job=self._jobs.get(timeout=.5)
            except queue.Empty:continue
            epoch,gen,start,nstart,count,far,near,context=job;expected,frame_end,meta=context
            match=None
            try:
                self._load();base=None;near_start=None;windows=[]
                anchor=None
                if frame_end is not None:
                    try:
                        h=json.loads(self.group.read_text(encoding="utf-8-sig"));anchor=native_reference_anchor(h,meta,gen,time.time()*1000)
                    except (OSError,ValueError,TypeError,KeyError,StopIteration):pass
                if anchor is not None:
                    far,start=causal_search_slice(far,start,anchor,frame_end)
                    ref_index,ref_end,unc=anchor;base=ref_end-(ref_index-start)*1000/RATE;near_start=frame_end-len(near)*1000/RATE
                    windows=prior_windows(self.priors,near_start,base)
                if base is None:
                    trim=max(0,len(far)-int(4.5*RATE));far=far[trim:];start+=trim
                    match=self.fallback.score(far,near,None if expected is None else expected-trim)
                else:
                    peaks=self.search.candidates(far,near,windows)
                    peaks=[p for p in peaks if near_start-base-p["lag"]*1000/RATE>=-unc]
                    tracks=self.tracks.observe(gen,count,base,near_start,peaks)
                    valid=[p for p in peaks if p["score"]>=.31]
                    if valid:
                        best=valid[0];chosen=best
                        # Repeated prior mode may win close competition but cannot
                        # suppress clearly stronger global evidence after a move.
                        for track in tracks:
                            for p in valid:
                                delay=near_start-base-p["lag"]*1000/RATE
                                if track["matches"]>=3 and abs(delay-track["delayMs"])<=3 and p["score"]>=best["score"]-.08:
                                    chosen=p;break
                            if chosen is not best:break
                        outside=[p["score"] for p in valid if abs(p["lag"]-chosen["lag"])>.020*RATE]
                        runner=max(outside,default=0.);tracked=any(t["matches"]>=3 and abs(near_start-base-chosen["lag"]*1000/RATE-t["delayMs"])<=3 for t in tracks)
                        if chosen["score"]-runner>=.08 or tracked:
                            match={"lag":chosen["lag"],"score":chosen["score"],"bands":chosen["bandScores"],"runner":runner,"constrained":tracked,
                                   "guidedPeaks":[{"delayMs":near_start-base-p["lag"]*1000/RATE,"score":p["score"],"prior":p["nearStoredPrior"]}for p in valid],"guidedTracks":tracks,"guidedPriorCount":len(windows),"guidanceVerified":tracked}
            except (OSError,ValueError,RuntimeError,KeyError,TypeError,StopIteration):
                match=None
            if self._closed.is_set():return
            self._results.put((epoch,gen,start,nstart,count,match))
    def _apply(self,result):
        epoch,gen,start,nstart,count,match=result
        if epoch==self._epoch and gen==self.generation==self.ref.generation and self.count-count<=2*RATE and match:
            self.guided_peaks=match.get("guidedPeaks",[]);self.guided_tracks=match.get("guidedTracks",[]);self.guided_prior_count=match.get("guidedPriorCount",0)
            self.guided_match_count=max((t["matches"]for t in self.guided_tracks),default=0) if match.get("guidanceVerified") else 0
        super()._apply(result)
