"""Numeric original packet provenance for exact selected AEC block.
No PCM copies or archive. Sender clock is not host monotonic or ADC."""
from collections import deque
import math
class PacketReceipts:
    def __init__(self):self.epoch=None;self.rows=deque(maxlen=16)
    def clear(self):self.epoch=None;self.rows.clear()
    def offer(self,m,received_ms,received_utc_ms=None):
        e=m.get("epoch");rate=m.get("sampleRate");first=m.get("sampleTime");n=m.get("sampleCount")
        if not e or not all(type(x)is int for x in (rate,first,n))or not 8000<=rate<=192000 or first<0 or n<=0:return False
        if e!=self.epoch:self.rows.clear();self.epoch=e
        lo=first*16000/rate;hi=(first+n)*16000/rate
        if self.rows and lo<self.rows[-1]["end16"]:return False
        upper=m.get("captureToReceiverUpperMs");lower=m.get("captureToReceiverLowerMs");receiver_utc=m.get("receiverArrivalUtcMs");uncertainty=m.get("clockUncertaintyMs")
        host_leg=None
        if isinstance(received_utc_ms,(int,float)) and isinstance(receiver_utc,(int,float)) and math.isfinite(received_utc_ms) and math.isfinite(receiver_utc):
            v=received_utc_ms-receiver_utc
            if v>=-1:host_leg=max(0.,v)+2.
        measured=bool(m.get("latencyBasis")=="first-observable-capture-to-owner-browser" and isinstance(upper,(int,float)) and isinstance(lower,(int,float)) and math.isfinite(upper) and math.isfinite(lower) and 0<=lower<=upper and isinstance(uncertainty,(int,float)) and math.isfinite(uncertainty) and uncertainty>=0 and host_leg is not None)
        self.rows.append({"measuredCallbackToHostUpperMs":upper+host_leg if measured else None,"start16":lo,"end16":hi,"sequence":m.get("sequence"),"sampleTime":first,"sampleCount":n,"hostReceivedMonoMs":received_ms,"sourceCallbackMonoMs":m.get("captureMonotonicMs"),"sourceCaptureGeneration":m.get("captureGeneration")})
        return True
    def block(self,e,first,end,now):
        if e!=self.epoch:return None
        rows=[r for r in self.rows if r["end16"]>first and r["start16"]<end]
        if not rows:return None
        # Require complete source interval; fractional rate conversion permits
        # only one sample lattice rounding, never missing packet fill.
        at=first
        for r in rows:
            if r["start16"]>at+1:return None
            at=max(at,r["end16"])
        if at<end-1:return None
        bounds=[r["measuredCallbackToHostUpperMs"]+max(0,now-r["hostReceivedMonoMs"]) for r in rows if r["measuredCallbackToHostUpperMs"] is not None]
        return {"measuredCallbackToAecReadyUpperMs":max(bounds) if len(bounds)==len(rows) else None,"firstOriginalSequence":rows[0]["sequence"],"lastOriginalSequence":rows[-1]["sequence"],"firstOriginalSampleTime":rows[0]["sampleTime"],"lastOriginalSampleEnd":rows[-1]["sampleTime"]+rows[-1]["sampleCount"],"firstHostReceiptMonoMs":rows[0]["hostReceivedMonoMs"],"lastHostReceiptMonoMs":rows[-1]["hostReceivedMonoMs"],"firstSourceCallbackMonoMs":rows[0]["sourceCallbackMonoMs"],"lastSourceCallbackMonoMs":rows[-1]["sourceCallbackMonoMs"],"sourceCaptureGeneration":rows[0]["sourceCaptureGeneration"],"hostFirstPacketToAecOutputMs":max(0,now-rows[0]["hostReceivedMonoMs"]),"hostLastPacketToAecOutputMs":max(0,now-rows[-1]["hostReceivedMonoMs"]),"sourceTimestampBasis":"browser-capture-callback-not-native-adc"}
