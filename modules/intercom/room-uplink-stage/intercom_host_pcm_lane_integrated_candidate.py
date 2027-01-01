"""Bounded in-process room mic lane for accepted intercom only.
All-known takes the exact current verified pink signal, while call-only retains
its distinct selected reference policy. No archives or separate capture.
No capture/network initiation. The authority and sink are supplied by owner
local accepted-call controller; neither a guest request nor a client flag opens it.
"""
from dataclasses import dataclass
from threading import Thread, Event
from queue import Queue,Full,Empty
from time import monotonic,time
import numpy as np
from selective_intercom_aec_candidate import SelectiveIntercomAEC,Call,FRAME

def apply_shared_gain(data, gain):
    """Use the base microphone's existing gain state, with per-mix headroom."""
    import numpy as np
    x=np.asarray(data,dtype=np.int16).astype(np.float32)
    peak=float(np.max(np.abs(x)))
    selected=min(max(0.,float(gain)),32000./peak) if peak else 1.
    return np.rint(x*selected).astype("<i2"),selected


@dataclass(frozen=True)
class Admission:
    session_id:str
    epoch:int
    mic_id:str
    mic_generation:int
    mode:str="call-only"
    denoise:bool=False

class IntercomHostLane:
    def __init__(self,current_admission,aligned_refs,publish,*,aec_factory=SelectiveIntercomAEC,clock=monotonic):
        self.current=current_admission;self.aligned_refs=aligned_refs;self.publish=publish
        self.aec_factory=aec_factory;self.clock=clock
        self.q=Queue(maxsize=2);self.stop=Event();self.dropped=0;self.processed=0;self.pink_unavailable=0
        self.worker=Thread(target=self._run,daemon=True,name="accepted-intercom-mic")
        self.worker.start()
    def offer(self,raw,frame_start,frame_end_ms,adc_end_ms,mic_id,mic_generation,*,pink=None,pink_gained=None,pink_quality=None,gain_value=1.0):
        a=self.current()
        if not isinstance(a,Admission) or (a.mic_id,a.mic_generation)!=(mic_id,mic_generation) or self.stop.is_set():return False
        x=np.asarray(raw,dtype=np.int16)
        if x.shape!=(FRAME,):return False
        if a.mode=="all-known":
            if pink is None or pink_gained is None:self.pink_unavailable+=1;return False
            quality=pink_quality or {}
            if quality.get("mode") not in ("cancelled","silent-reference") or quality.get("referenceCoverage") not in ("complete","rain-only") or quality.get("unavailableSources") or quality.get("missingPhysicalGroupRenderers"):self.pink_unavailable+=1;return False
            x=np.asarray(pink,dtype=np.int16);gained=np.asarray(pink_gained,dtype=np.int16)
            if x.shape!=(FRAME,) or gained.shape!=(FRAME,):return False
            shared=(gained.copy(),{"mode":quality["mode"],"coverage":quality["referenceCoverage"],"cancelledSources":list(quality.get("cancelledSources",[])),"micInput":"jarvis-pink","gain":round(float(gain_value),3)})
        else:shared=None
        item=(a,x.copy(),frame_start,frame_end_ms,adc_end_ms,self.clock(),shared,float(gain_value) if pink_gained is not None else 1.0)
        try:self.q.put_nowait(item);return True
        except Full:self.dropped+=1;return False
    def _run(self):
        proc=None;bound=None;last=None;denoiser=None
        try:
            while not self.stop.is_set():
                try:a,x,start,end,adc,enqueued,shared,gain_value=self.q.get(timeout=.08)
                except Empty:
                    if bound is not None and self.current()!=bound:
                        if proc:proc.close();proc=None
                        if denoiser:denoiser.close();denoiser=None
                        bound=None;last=None
                    continue
                if self.current()!=a or self.clock()-enqueued>.24:
                    self.dropped+=1;continue
                if bound!=a or last is not None and start!=last+FRAME:
                    if proc:proc.close()
                    if denoiser:denoiser.close();denoiser=None
                    proc=self.aec_factory() if a.mode=="call-only" else None;bound=a
                last=start
                try:
                    if a.mode=="all-known":
                        y,quality=shared
                        quality={**quality,"policy":a.mode,"denoise":False,"microphonePublished":True}
                        if a.denoise:
                            try:
                                if denoiser is None:
                                    from intercom_ambient_denoise_candidate import AmbientDenoiser
                                    denoiser=AmbientDenoiser()
                                y,applied=apply_shared_gain(denoiser(x),gain_value)
                                quality.update(denoise=True,denoiseDelaySamples=denoiser.delay_samples,gain=round(applied,3))
                            except (ImportError,OSError,RuntimeError):quality["denoiseUnavailable"]=True
                    else:
                        destinations,refs=self.aligned_refs(a,start,end,adc,x)
                        c=Call(a.session_id,a.mic_id,True,True,"host")
                        y,quality=proc.process(x,c,a.mode,destinations,refs,a.mic_generation,start,denoise=a.denoise)
                        # Same bounded gain law, after selective AEC/optional denoise.
                        # Never amplify unverified or training echo passthrough.
                        if y is not None and quality.get("mode") in ("cancelled","silent-reference") and quality.get("coverage")=="complete":
                            y,applied=apply_shared_gain(y,gain_value)
                            quality["gain"]=round(applied,3)
                        else:quality["gain"]=1.
                        quality["micInput"]="selective-call-only"
                    # Recheck immediately before owner-local sink. Sink independently
                    # checks exact session/epoch to enforce time-of-use admission.
                    if y is not None and self.current()==a and not self.stop.is_set():
                        self.publish(a,y.tobytes(),{"frameStart":start,"frameEndMs":end,"adcEndMs":adc,"sampleRate":16000,"channels":1,"processedUtcMs":round(time()*1000,1),"queueAgeMs":round((self.clock()-enqueued)*1000,1),**quality})
                        self.processed+=1
                except Exception:
                    self.dropped+=1
                    if proc:proc.close();proc=None
                    if denoiser:denoiser.close();denoiser=None
                    bound=None;last=None
        finally:
            if proc:proc.close()
            if denoiser:denoiser.close()
    def close(self):
        self.stop.set();self.worker.join(timeout=.5)
