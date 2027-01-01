"""Numeric browser per-mic phase proof; accepts current independently matched
windows from existing BandLag worker, never assumes browser wall == ADC clock.
No PCM capture, network, playback, persistence or heavy imports here.
"""
from collections import deque
import math
RATE=16000
class BrowserPhaseConfirmation:
    def __init__(self):self.identity=None;self.windows=deque(maxlen=4);self.proof=None;self.prior=None;self.alignment_generation=0
    def reset(self):self.identity=None;self.windows.clear();self.proof=None;self.prior=None;self.alignment_generation+=1
    def observe(self,*,source_id,source_epoch,capture_generation,near_start16,near_end16,
                ref_meta,ref_generation,far_start,far_count,ref_end_utc_ms,match,reference_uncertainty_ms):
        # The frame/sample index belongs to the browser's own clock. The native
        # reference anchor is independently mapped to Box UTC by its source lane.
        uid=ref_meta.get("endpointUid");basis=ref_meta.get("sourceClockBasis")
        ident=(source_id,source_epoch,capture_generation,uid,basis,ref_generation,ref_meta.get("groupEpoch"),ref_meta.get("groupRevision"))
        if ident!=self.identity:self.reset();self.identity=ident
        if not uid or not basis or ref_meta.get("referenceAnchorGeneration")!=ref_generation or not isinstance(ref_meta.get("referenceEndSampleIndex"),int):
            return {"status":"no-native-anchor"}
        if not all(isinstance(x,(int,float))and math.isfinite(x)for x in (near_start16,near_end16,far_start,far_count,ref_end_utc_ms,reference_uncertainty_ms)) or reference_uncertainty_ms<0:
            return {"status":"invalid-window-clock"}
        if near_end16-near_start16<12000:return {"status":"window-too-short"}
        if not match:return {"status":"no-current-acoustic-match"}
        lag=match.get("lag");score=match.get("score");runner=match.get("runner")
        if not isinstance(lag,int)or lag<0 or lag+near_end16-near_start16>far_count or not all(isinstance(x,(int,float))and math.isfinite(x)for x in(score,runner)):
            return {"status":"invalid-match"}
        # Same acceptance basis as current BandLag; do not confirm a match just
        # because it falls near a stale historical prior.
        if score<.31 or score-runner<.08:return {"status":"ambiguous-current-match"}
        if any(near_start16<w[1] and near_end16>w[0] for w in self.windows):return {"status":"overlap-not-independent"}
        phase=ref_end_utc_ms+(far_start+lag-ref_meta["referenceEndSampleIndex"])*1000/RATE-near_start16*1000/RATE
        if self.windows and abs(phase-self.windows[-1][2])>4:
            # Strong changed acoustic phase invalidates old proof immediately,
            # without treating a transport discontinuity as physical distance.
            self.windows.clear();self.proof=None;self.prior=None;self.alignment_generation+=1
        self.windows.append((near_start16,near_end16,phase,reference_uncertainty_ms))
        if len(self.windows)<2:return {"status":"provisional-current-match","phaseAnchorUtcMs":phase}
        anchor=sum(w[2]for w in self.windows)/len(self.windows)
        spread=max(abs(w[2]-anchor)for w in self.windows)
        uncertainty=max(w[3]for w in self.windows)+spread
        self.prior={"sourceId":source_id,"sourceEpoch":source_epoch,"captureGeneration":capture_generation,"endpointUid":uid,"referencePhaseAnchorUtcMs":anchor,"uncertaintyMs":uncertainty,"matchedWindows":len(self.windows),"verifiedForSearchPrior":True,"verifiedForWarmSeed":False,"nativeReferenceBasis":basis}
        self.proof={"sourceId":source_id,"sourceEpoch":source_epoch,"captureGeneration":capture_generation,"referenceSignature":(uid,ref_generation,0),"matchingWindows":len(self.windows),"alignmentGeneration":self.alignment_generation,"currentEvidence":True}
        return {"status":"current-phase-confirmed","prior":self.prior.copy(),"proof":self.proof.copy()}
if __name__=="__main__":
    p=BrowserPhaseConfirmation()
    args=dict(source_id="browser",source_epoch="e",capture_generation=1,ref_meta={"endpointUid":"speaker","sourceClockBasis":"native","referenceAnchorGeneration":3,"referenceEndSampleIndex":48000},ref_generation=3,far_start=0,far_count=48000,ref_end_utc_ms=4000,reference_uncertainty_ms=2.)
    def observe(i,lag,**extra):
        return p.observe(**{**args,**extra,"near_start16":i,"near_end16":i+12000,"match":{"lag":lag,"score":.45,"runner":.2}})
    assert observe(0,1000)["status"]=="provisional-current-match"
    assert observe(6400,7400)["status"]=="overlap-not-independent"
    q=observe(12000,13000);assert q["status"]=="current-phase-confirmed" and q["proof"]["matchingWindows"]==2
    assert observe(24000,25080)["status"]=="provisional-current-match" and p.proof is None
    assert observe(0,1000,source_epoch="changed")["status"]=="provisional-current-match"
    assert observe(0,1000,source_epoch="changed",capture_generation=2)["status"]=="provisional-current-match"
    print("distinct windows confirm; overlap, phase movement, browser epoch and capture gap invalidate prior proof")
