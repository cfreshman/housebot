"""Source-only continuous speech-conditioned gain for existing shared near-end graph.
One installed Silero VAD, no new capture, output device, or network. Input is
already AEC-processed int16 16kHz mono; output preserves every sample in order.
"""
from collections import deque
import math,time
import numpy as np
RATE=16000
FRAME=1280
TARGET=2970.
EPS=1e-12
def db(x):return 20*math.log10(max(EPS,float(x)))
def power(x):
    a=np.asarray(x,dtype=np.float64)
    return float(np.mean((a-a.mean())**2))
class DetectorNormalizer:
    """Existing MicGain shape used only for detector input, NOT output audio."""
    def __init__(self):
        self.room=deque(maxlen=64);self.gain=1.
    def apply(self,x,*,learn=True):
        p=math.sqrt(power(x));peak=float(np.max(np.abs(x.astype(np.float64))))
        if not peak:
            if learn:self.room.append(0.)
            self.gain=1.;return x
        floor=max(12.,float(np.percentile(self.room,20))) if len(self.room)>=6 else max(12.,p)
        if learn:self.room.append(p)
        strength=min(1.,max(0.,(p/floor-1.25)/1.25))
        wanted=1.+strength*(min(24.,max(1.,TARGET/max(1.,p)))-1.)
        self.gain=min(wanted,self.gain+.5*(wanted-self.gain)) if wanted>self.gain else wanted
        self.gain=min(self.gain,32000/peak)
        return np.rint(x.astype(np.float64)*self.gain).astype("<i2")
class SpeechConditionedAGC:
    """A continuously applied gain. VAD updates the target, never gates PCM.
    One causal noise/voice estimate per mic generation; no lookahead buffer.
    """
    def __init__(self,vad=None,*,measurement=None,output_rms_limit=None):
        if vad is None:
            from openwakeword.vad import VAD
            vad=VAD(n_threads=1)
        self.vad=vad;self.measurement=measurement;self.output_rms_limit=output_rms_limit;self.reset()
    def reset(self):
        self.vad.reset_states();self.norm=DetectorNormalizer()
        self.noise=deque(maxlen=100);self.gain=1.;self.voice_rms=None
        self.hold_frames=0;self.suspect_frames=0;self.last=None;self.latest_rms=0.;self.detector_pcm=None
        self.remembered_gain_db=0.;self.remembered_level_db=None;self.silent_frames=0;self.was_strong=False;self.playback_hold_frames=0
        if self.measurement is not None:self.measurement.reset()
    def process(self,data,*,learn=True,external_normalized_vad=None,voice_evidence=None):
        x=np.asarray(data)
        if x.dtype!=np.int16 or x.shape!=(FRAME,):raise ValueError("exact 80ms 16kHz signed mono PCM required")
        normalized=self.norm.apply(x,learn=learn);self.detector_pcm=normalized
        p=float(self.vad.predict(normalized,frame_size=640) if external_normalized_vad is None else external_normalized_vad)
        if not math.isfinite(p) or not 0<=p<=1:raise ValueError("invalid VAD score")
        energy=power(x);rms=math.sqrt(energy);peak=float(np.max(np.abs(x.astype(np.float64))))
        floor=float(np.median(self.noise)) if len(self.noise)>=4 else None
        snr=None if floor is None else 10*math.log10(max(EPS,energy-floor)/max(EPS,floor))
        # Learn only credible nonvoice, no label from total mixture. Freeze
        # background learning during shared conversation if configured.
        evidence=voice_evidence if isinstance(voice_evidence,dict) else {}
        far_active=evidence.get("farActive") is True
        # Aligned reference traffic alone is not proof of nonzero playback.
        # Hold reference-conditioned gain for a short causal acoustic tail.
        if far_active or evidence.get("playbackRecent") is True:self.playback_hold_frames=5
        else:self.playback_hold_frames=max(0,self.playback_hold_frames-1)
        playback_protected=far_active or evidence.get("playbackRecent") is True or self.playback_hold_frames>0
        independent=evidence.get("independentRms")
        if not isinstance(independent,(int,float)) or not math.isfinite(independent) or independent<0:independent=None
        tested=isinstance(evidence.get("sources"),int) and evidence["sources"]>0
        noise_rms=max(12.,math.sqrt(floor)) if floor is not None else 12.
        self_only=bool(playback_protected and tested and evidence.get("coherentOnly") is True and independent is not None and independent<=1.5*noise_rms)
        # A weakly correlated echo is NOT evidence of an independent human.
        # Require positive, upstream reference-conditioned near confirmation.
        independent_near=bool(playback_protected and evidence.get("independentConfirmed") is True and independent is not None and independent>0 and not self_only)
        # Raw normalized VAD remains independent and unchanged. This affects
        # only output gain and memory; there is never a PCM suppression gate.
        # Preserve the previous wake/session onset policy separately.
        # Broader output gain protection must never become a new VAD gate.
        legacy_far=evidence.get("legacyFarActive") is True if "legacyFarActive" in evidence else (evidence.get("farActive") is True or tested)
        onset_self=bool(legacy_far and tested and evidence.get("coherentOnly") is True and independent is not None and independent<=1.5*noise_rms)
        onset_unconfirmed=bool(legacy_far and (not tested or independent is None or independent<=1.5*noise_rms))
        gain_unconfirmed=bool(playback_protected and not independent_near)
        no_boost=self_only or gain_unconfirmed
        decision_p=0. if no_boost else p
        memory_allowed=not playback_protected or independent_near
        if learn and p<.2 and not no_boost:self.noise.append(energy)
        self.latest_rms=rms
        strong=decision_p>=.5
        onset=strong and not self.was_strong
        # Decay retained *information*, not applied gain. 12s e-fold / 8.3s half-life.
        if not strong:
            self.silent_frames+=1;self.remembered_gain_db*=math.exp(-(FRAME/RATE)/12.)
        prior_db=self.remembered_gain_db;prior_silence_ms=self.silent_frames*FRAME/RATE*1000
        self.was_strong=strong
        raw_excess=(max(EPS,energy-floor) if floor is not None and snr>=0 else None)
        refined=self.measurement.process(x,decision_p,raw_excess,snr,learn and not no_boost) if self.measurement is not None else None
        # Faint/ambiguous onset: retain original samples, allow only a modest
        # boost after successive moderate detector evidence, never amplify
        # an isolated high-energy transient as speech.
        suspect=decision_p>=.2 and (floor is None or snr>=-3)
        self.suspect_frames=self.suspect_frames+1 if suspect else 0
        current_voice_target=None
        if no_boost:
            # Do not carry a speech hold or uncertain boost into coherent
            # playback. Release applied gain, retain all microphone samples.
            self.hold_frames=0;self.voice_rms=None;wanted=1.;mode="self-dominated" if self_only else "far-near-unconfirmed"
        elif strong:
            excess=refined if refined is not None else raw_excess
            measured=math.sqrt(excess) if excess is not None else rms
            current_voice_target=min(24.,max(1.,TARGET/max(1.,measured)))
            if self.voice_rms is None:self.voice_rms=measured
            else:
                a=.35 if measured>self.voice_rms else .2
                self.voice_rms+=(measured-self.voice_rms)*a
            self.hold_frames=2
            wanted=min(24.,max(1.,TARGET/max(1.,self.voice_rms),self.norm.gain))
            mode="voiced"
        elif self.hold_frames and (floor is None or energy>=2*floor or p>=.2):
            self.hold_frames-=1
            wanted=self.gain;mode="hold"
        elif self.suspect_frames>=2:
            wanted=min(2.,max(1.,TARGET/max(1.,rms)));mode="uncertain"
        else:
            self.hold_frames=0;wanted=1.;mode="unconfirmed"
            if p<.2:self.voice_rms=None
        # ~160ms attack toward target (in dB), ~240ms release, sample ramp
        # across this block. No hard mute, no discarded intervals. Peak cap
        # is immediate and only attenuation below unity needed for headroom.
        start=self.gain
        alpha=1. if no_boost else .75 if wanted>start and strong else .5 if wanted>start else 1/3
        end=10**((db(start)+(db(wanted)-db(start))*alpha)/20)
        if strong:end=max(end,min(24.,max(1.,self.norm.gain))) # never below existing detector-normalization gain at block end
        cap=32000/peak if peak else 24.
        # A separate listening path can request an ordinary conversational RMS
        # target for applied boost. Detector normalization stays independent.
        if self.output_rms_limit is not None and rms>0:
            cap=min(cap,max(1.,float(self.output_rms_limit)/rms))
        # Critically cap AFTER any normalized detector gain floor. The
        # detector remains unchanged, but its boost cannot undo AEC during
        # playback with no independently confirmed near voice.
        gain_cap=min(cap,1.) if no_boost else cap
        start=min(start,cap);end=min(end,gain_cap)
        # At a newly confirmed onset, use decayed prior only when it is
        # compatible with this frame's fresh level and physical peak cap.
        # Ramp from the ACTUAL applied gain over 12ms; no jump or pre-VAD
        # amplification. The rest of the frame interpolates back to end.
        prior_target=None
        if onset and memory_allowed and prior_db>db(start) and current_voice_target is not None:
            prior_target=min(10**(prior_db/20),current_voice_target,end,cap)
            if prior_target<=start+(end-start)*(.012/(FRAME/RATE)):prior_target=None
        if no_boost and start>1.:
            ramp_samples=round(.012*RATE)
            ramp=np.concatenate((np.linspace(start,end,ramp_samples,endpoint=False),np.full(FRAME-ramp_samples,end)))
        elif prior_target is not None:
            ramp_samples=round(.012*RATE)
            ramp=np.concatenate((np.linspace(start,prior_target,ramp_samples,endpoint=False),np.linspace(prior_target,end,FRAME-ramp_samples)))
        else:ramp=np.linspace(start,end,FRAME,dtype=np.float64)
        # Learn only confident evidence; don't learn from ambiguous music,
        # transients, or the release tail. Lower target after louder position
        # change quickly. Uncertain/no speech never uses or refreshes prior.
        if strong:
            if memory_allowed and p>=.65 and (floor is None or (snr is not None and snr>=0)):
                near_level=independent if playback_protected else measured
                near_target=min(current_voice_target,max(1.,TARGET/max(1.,near_level)))
                observed_db=db(max(1.,min(near_target,cap)))
                a=.65 if observed_db<self.remembered_gain_db else .35
                self.remembered_gain_db+=(observed_db-self.remembered_gain_db)*a
                self.remembered_level_db=db(near_level/32768)
            self.silent_frames=0
        out=np.rint(x.astype(np.float64)*ramp).astype("<i2")
        self.gain=end
        self.last={"vad":p,"mode":mode,"rawRmsDbfs":db(rms/32768),
            "speechEstimateDbfs":None if not strong or (floor is not None and snr<0) else db(math.sqrt(refined if refined is not None else raw_excess if raw_excess is not None else energy)/32768),
            "spectralMeasurementUsed":refined is not None,
            "estimateBasis":"speech-conditioned excess over recent low-VAD level" if floor is not None else "unconfirmed noise floor; mixture level only",
            "excessSnrDb":snr,"gainStartDb":db(start),"gainEndDb":db(end),
            "peakLimited":cap<max(1.,wanted),"outPeak":int(np.max(np.abs(out.astype(np.int32)))),
            "rememberedGainDb":self.remembered_gain_db,"rememberedVoiceLevelDbfs":self.remembered_level_db,
            "priorSilenceMs":prior_silence_ms,"priorUsedDb":None if prior_target is None else db(prior_target),"speechOnset":onset,
            "referenceConditionedSelf":self_only,"referenceConditionedNear":independent_near,"referenceOnsetSelf":onset_self,"referenceOnsetUnconfirmed":onset_unconfirmed,"referenceGainUnconfirmed":gain_unconfirmed,"referencePlaybackProtected":playback_protected,"referenceGainCapDb":db(gain_cap),"playbackHangoverMs":self.playback_hold_frames*FRAME/RATE*1000,"farActive":far_active,"memoryUpdateEligible":memory_allowed,
            "referenceIndependentRms":independent,"referenceCorrelation":evidence.get("correlation")}
        return out






