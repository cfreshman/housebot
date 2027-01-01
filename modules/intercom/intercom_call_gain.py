"""Speech-conditioned gain on the existing selective intercom AEC signal."""
import numpy as np
from speech_conditioned_agc import SpeechConditionedAGC
from spectral_speech_measurement import BandMeasurement
from causal_residual_evidence import CausalResidualEvidence

class CallGain:
    def __init__(self,agc=None):
        self.agc=agc if agc is not None else SpeechConditionedAGC(measurement=BandMeasurement(),output_rms_limit=4100.)
        self.evidence=CausalResidualEvidence()
    def reset(self):
        self.agc.reset();self.evidence.reset()
    def process(self,pcm,quality,refs,at):
        verified=quality.get("coverage")=="complete" and quality.get("mode") in ("cancelled","silent-reference")
        selected=set(quality.get("cancelledSources",[]))
        frames={};sources={}
        for r in refs:
            if not r.verified or r.silent or r.pcm is None or r.source_id not in selected:continue
            lead=r.lead_samples
            if not isinstance(lead,int) or lead<0 or lead>16000:continue
            x=np.asarray(r.pcm,dtype=np.int16)
            if x.shape!=pcm.shape:continue
            rms=float(np.sqrt(np.mean(x.astype(float)**2)))
            frames[r.source_id]=x
            sources[r.source_id]={"referenceVerified":True,"mode":"aligned","referenceGeneration":r.reference_generation,"offset":r.alignment_generation,"leadSamples":lead,"referenceRms":rms}
        if not verified:
            self.evidence.history.clear()
            ev={"farActive":True,"playbackRecent":True,"legacyFarActive":True}
        else:
            ev=self.evidence.offer(pcm,frames,sources,at) if frames else {}
            if not frames:self.evidence.history.clear()
            playback=self.evidence.observe_playback(sources,at)
            ev=self.evidence.condition_gain(ev,playback)
            ev["legacyFarActive"]=playback["farActive"]
            # An unmeasured aligned source is not evidence of independent speech.
            if selected-set(frames):ev.update(farActive=True,playbackRecent=True,independentConfirmed=False)
        out=self.agc.process(pcm,learn=verified,voice_evidence=ev)
        # Preserve the existing rule: no gain on training or partial coverage.
        if not verified:out=pcm.copy()
        g=self.agc.last or {}
        def level(x):return round(20*np.log10(max(1e-8,float(np.std(x.astype(float)))/32768)),2)
        return out,{"gain":round(float(self.agc.gain),3) if verified else 1.,"gainMode":str(g.get("mode","unconfirmed")),"speechVad":round(float(g.get("vad",0.)),3),"farActive":ev.get("farActive") is True,"preGainDbfs":level(pcm),"postGainDbfs":level(out),"postGainPeak":int(np.max(np.abs(out.astype(np.int32))))}
