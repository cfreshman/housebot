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
        self.aec_factory=aec_factory;self.clock=clock;self.last_call_quality={}
        self.q=Queue(maxsize=2);self.stop=Event();self.dropped=0;self.processed=0;self.pink_unavailable=0;self.pink_unavailable_reasons={};self.pink_unavailable_sources={}
        self.warm_gain=None
        from intercom_ambient_denoise_candidate import AmbientDenoiseFactory
        self.denoise_factory=AmbientDenoiseFactory()
        self.worker=Thread(target=self._run,daemon=True,name="accepted-intercom-mic")
        self.worker.start()
        Thread(target=self._warm_gain,daemon=True,name="intercom-speech-gain-warm").start()
    def _warm_gain(self):
        try:
            from intercom_call_gain import CallGain
            g=CallGain()
            if not self.stop.is_set():self.warm_gain=g
        except (ImportError,OSError,ValueError,RuntimeError):pass
    def offer(self,raw,frame_start,frame_end_ms,adc_end_ms,mic_id,mic_generation,*,pink=None,pink_gained=None,pink_quality=None,gain_value=1.0):
        a=self.current()
        if not isinstance(a,Admission) or (a.mic_id,a.mic_generation)!=(mic_id,mic_generation) or self.stop.is_set():return False
        x=np.asarray(raw,dtype=np.int16)
        if x.shape!=(FRAME,):return False
        if a.mode=="all-known":
            quality=pink_quality or {}
            if pink is None or pink_gained is None or quality.get("mode") not in ("cancelled","silent-reference") or quality.get("referenceCoverage") not in ("complete","rain-only") or quality.get("unavailableSources") or quality.get("missingPhysicalGroupRenderers"):
                self.pink_unavailable+=1
                # Fixed vocabulary + exact enrolled reference IDs; cumulative
                # numeric reasons only, no audio/history/transcript retention.
                rejected=quality.get("filterRejections",[])
                why=next((v for v in ("bank-training","residual-quality","quiet-reference-unverified") if v in rejected),None)
                if quality.get("unavailableSources") or quality.get("missingPhysicalGroupRenderers"):
                    why="reference-unavailable"
                    for source in set(quality.get("unavailableSources",[])[:16]):
                        if isinstance(source,str) and len(source)<=100:self.pink_unavailable_sources[source]=self.pink_unavailable_sources.get(source,0)+1
                elif quality.get("referenceCoverage") not in ("complete","rain-only"):why="coverage-incomplete"
                elif why is None:why="pink-not-processed" if pink is None else "pink-invalid"
                self.pink_unavailable_reasons[why]=self.pink_unavailable_reasons.get(why,0)+1
                return False
            x=np.asarray(pink,dtype=np.int16);gained=np.asarray(pink_gained,dtype=np.int16)
            if x.shape!=(FRAME,) or gained.shape!=(FRAME,):return False
            shared=(gained.copy(),{"mode":quality["mode"],"coverage":quality["referenceCoverage"],"cancelledSources":list(quality.get("cancelledSources",[])),"micInput":"jarvis-pink","gain":round(float(gain_value),3)})
        else:shared=None
        item=(a,x.copy(),frame_start,frame_end_ms,adc_end_ms,self.clock(),shared,float(gain_value) if pink_gained is not None else 1.0)
        try:self.q.put_nowait(item);return True
        except Full:self.dropped+=1;return False
    def _run(self):
        proc=None;bound=None;last=None;denoiser=None;call_gain=None
        try:
            while not self.stop.is_set():
                try:a,x,start,end,adc,enqueued,shared,gain_value=self.q.get(timeout=.08)
                except Empty:
                    if bound is not None and self.current()!=bound:
                        if proc:proc.close();proc=None
                        if denoiser:denoiser.close();denoiser=None
                        bound=None;last=None;call_gain=None
                    continue
                if self.current()!=a or self.clock()-enqueued>.24:
                    self.dropped+=1;continue
                if bound!=a or last is not None and start!=last+FRAME:
                    if proc:proc.close()
                    if denoiser:denoiser.close();denoiser=None
                    proc=(self.aec_factory(denoiser_factory=self.denoise_factory) if self.aec_factory is SelectiveIntercomAEC else self.aec_factory()) if a.mode=="call-only" else None;bound=a
                    call_gain=self.warm_gain if a.mode=="call-only" else None
                    if call_gain is not None:call_gain.reset()
                last=start
                try:
                    if a.mode=="all-known":
                        y,quality=shared
                        quality={**quality,"policy":a.mode,"denoise":False,"microphonePublished":True}
                        if a.denoise:
                            try:
                                if denoiser is None:
                                    denoiser=self.denoise_factory()
                                y,applied=apply_shared_gain(denoiser(x),gain_value)
                                from intercom_ambient_denoise_candidate import denoise_quality
                                quality.update(denoise_quality(denoiser),gain=round(applied,3))
                            except (ImportError,OSError,RuntimeError):quality["denoiseUnavailable"]=True
                    else:
                        destinations,refs=self.aligned_refs(a,start,end,adc,x)
                        c=Call(a.session_id,a.mic_id,True,True,"host")
                        y,quality=proc.process(x,c,a.mode,destinations,refs,a.mic_generation,start,denoise=a.denoise)
                        # Same established speech-conditioned gain algorithm, with
                        # independent state on this separately cancelled signal.
                        # Jarvis strict-reference availability must not reset it.
                        if y is not None:
                            try:
                                if call_gain is None and self.warm_gain is not None:
                                    call_gain=self.warm_gain;call_gain.reset()
                                if call_gain is None:raise RuntimeError("Call gain warming")
                                y,g=call_gain.process(y,quality,refs,end)
                                quality.update(g)
                            except (ImportError,OSError,ValueError,RuntimeError):
                                quality.update(gain=1.,gainUnavailable=True)
                                call_gain=None
                        quality["micInput"]="selective-call-only"
                        self.last_call_quality={k:quality[k] for k in ("mode","coverage","gain","gainMode","speechVad","farActive","gainUnavailable","preGainDbfs","postGainDbfs","postGainPeak") if k in quality}
                    # Recheck immediately before owner-local sink. Sink independently
                    # checks exact session/epoch to enforce time-of-use admission.
                    if y is not None and self.current()==a and not self.stop.is_set():
                        self.publish(a,y.tobytes(),{"frameStart":start,"frameEndMs":end,"adcEndMs":adc,"sampleRate":16000,"channels":1,"processedUtcMs":round(time()*1000,1),"queueAgeMs":round((self.clock()-enqueued)*1000,1),**quality})
                        self.processed+=1
                except Exception:
                    self.dropped+=1
                    if proc:proc.close();proc=None
                    if denoiser:denoiser.close();denoiser=None
                    bound=None;last=None;call_gain=None
        finally:
            if proc:proc.close()
            if denoiser:denoiser.close()
    def close(self):
        self.stop.set();self.worker.join(timeout=.5);self.denoise_factory.close()
