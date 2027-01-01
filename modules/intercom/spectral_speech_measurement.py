"""Optional spectral measurement-only candidates. Never emits enhanced PCM to decoder."""
import math
from collections import deque
import numpy as np
from scipy.signal import butter,sosfilt,sosfilt_zi
from gtcrn_shadow import StreamingGTCRN,H
EPS=1e-12
def power(x):
    a=np.asarray(x,dtype=np.float64);return float(np.mean((a-a.mean())**2))
def valid_ratio(estimate,raw):
    # No spectral certainty when model and broadband estimate disagree wildly.
    if raw is None or raw<=0 or estimate is None or not np.isfinite(estimate):return False
    return .5<=estimate/raw<=2.
class BandMeasurement:
    """Causal speech-band energy, noise floor only low VAD; observed ratio
    learned from high-SNR confident voice (no assumed microphone response).
    """
    def __init__(self):
        self.sos=butter(3,[180.,3500.],btype="bandpass",fs=16000,output="sos")
        self.reset()
    def reset(self):
        self.zi=np.zeros((len(self.sos),2));self.floor=deque(maxlen=100);self.ratios=deque(maxlen=100)
    def process(self,x,p,raw_excess,snr,learn=True):
        y,self.zi=sosfilt(self.sos,x.astype(float),zi=self.zi)
        b=power(y);noise=float(np.median(self.floor)) if len(self.floor)>=4 else None
        if learn and p<.2:self.floor.append(b)
        if noise is None or p<.5 or raw_excess is None or raw_excess<=0:return None
        excess=max(0.,b-noise)
        if snr is not None and snr>=10:
            q=excess/raw_excess
            if .1<=q<=1.2:self.ratios.append(q)
        if len(self.ratios)<4:return None
        estimate=excess/float(np.median(self.ratios))
        return estimate if valid_ratio(estimate,raw_excess) else None
class GTCRNMeasurement:
    """Model output is aligned only to its own *delayed* source hop. The
    newest 16ms remains unavailable, so use a trailing estimate, never
    delay or substitute the actual output PCM.
    """
    def __init__(self,model_path):
        self.model=StreamingGTCRN(model_path);self.reset()
    def reset(self):
        self.model.reset();self.previous=np.zeros(H,dtype=np.float32);self.seen=False
    def process(self,x,p,raw_excess,snr,learn=True):
        a=x.astype(np.float32)/32768.;ref=np.r_[self.previous,a[:-H]]
        y=np.concatenate([self.model.process(a[i:i+H]) for i in range(0,len(a),H)])
        self.previous=a[-H:].copy()
        if not self.seen:self.seen=True;return None
        if p<.5 or raw_excess is None or raw_excess<=0:return None
        denom=np.linalg.norm(y)*np.linalg.norm(ref)
        corr=float(np.dot(y,ref)/(denom+EPS))
        estimate=power(y)*32768.**2
        # Only use closely preserved waveform where current frame and delayed
        # trailing energy are compatible. Otherwise fallback to raw estimate.
        trailing=power(ref)*32768.**2;current=power(x)
        if corr<.90 or not .5<=trailing/max(EPS,current)<=2:return None
        return estimate if valid_ratio(estimate,raw_excess) else None
