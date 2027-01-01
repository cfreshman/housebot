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
    def __init__(self,vad=None,*,measurement=None):
        if vad is None:
            from openwakeword.vad import VAD
            vad=VAD(n_threads=1)
        self.vad=vad;self.measurement=measurement;self.reset()
    def reset(self):
        self.vad.reset_states();self.norm=DetectorNormalizer()
        self.noise=deque(maxlen=100);self.gain=1.;self.voice_rms=None
        self.hold_frames=0;self.suspect_frames=0;self.last=None;self.latest_rms=0.;self.detector_pcm=None
        if self.measurement is not None:self.measurement.reset()
    def process(self,data,*,learn=True,external_normalized_vad=None):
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
        if learn and p<.2:self.noise.append(energy)
        self.latest_rms=rms
        strong=p>=.5
        raw_excess=(max(EPS,energy-floor) if floor is not None and snr>=0 else None)
        refined=self.measurement.process(x,p,raw_excess,snr,learn) if self.measurement is not None else None
        # Faint/ambiguous onset: retain original samples, allow only a modest
        # boost after successive moderate detector evidence, never amplify
        # an isolated high-energy transient as speech.
        suspect=p>=.2 and (floor is None or snr>=-3)
        self.suspect_frames=self.suspect_frames+1 if suspect else 0
        if strong:
            excess=refined if refined is not None else raw_excess
            measured=math.sqrt(excess) if excess is not None else rms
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
        alpha=.75 if wanted>start and strong else .5 if wanted>start else 1/3
        end=10**((db(start)+(db(wanted)-db(start))*alpha)/20)
        if strong:end=max(end,min(24.,max(1.,self.norm.gain))) # never below existing detector-normalization gain at block end
        cap=32000/peak if peak else 24.
        start=min(start,cap);end=min(end,cap)
        ramp=np.linspace(start,end,FRAME,dtype=np.float64)
        out=np.rint(x.astype(np.float64)*ramp).astype("<i2")
        self.gain=end
        self.last={"vad":p,"mode":mode,"rawRmsDbfs":db(rms/32768),
            "speechEstimateDbfs":None if not strong or (floor is not None and snr<0) else db(math.sqrt(refined if refined is not None else raw_excess if raw_excess is not None else energy)/32768),
            "spectralMeasurementUsed":refined is not None,
            "estimateBasis":"speech-conditioned excess over recent low-VAD level" if floor is not None else "unconfirmed noise floor; mixture level only",
            "excessSnrDb":snr,"gainStartDb":db(start),"gainEndDb":db(end),
            "peakLimited":cap<max(1.,wanted),"outPeak":int(np.max(np.abs(out.astype(np.int32))))}
        return out




