"""Numeric actual physical render -> ADC delay receipts. Never seeds a filter.
Persist only confirmed unique, independent real matches in a known clock basis."""
from pathlib import Path
from aec_persistent_timing_candidate import DelayLearner,ReferenceAnchor,delay_from_verified_alignment
from aec_reference_block_clock_candidate import local_qpc_wall_anchor
import json,time,math,os
from collections import deque
from statistics import median
from dataclasses import asdict
def adc_frame_end_ms(timing,wall_ms,samples,rate=16000):
    try:
        adc=float(timing.inputBufferAdcTime); now=float(timing.currentTime)
        if not (math.isfinite(adc) and math.isfinite(now) and adc>0 and now>0 and 0<=now-adc<2):return None
        return wall_ms-(now-adc-samples/rate)*1000
    except (AttributeError,ValueError,TypeError):return None
class PathTimingReceipt:
    def __init__(self,directory,group_status):
        self.path=Path(directory)/"verified-physical-path-delays.candidate.json";self.group=Path(group_status);self.learners={};self.last={};self.results={};self.rain_recent=deque(maxlen=12);self.rain_identity=None;self.hub=None;self.hubAt=0.
    def observe(self,frame_end_ms,adc_end_ms,mic,info):
        if not isinstance(mic,dict):return
        adc_valid=adc_end_ms is not None
        if not adc_valid:adc_end_ms=frame_end_ms
        mic_id=str(mic.get("name",""))+"|"+str(mic.get("hostapi",""))
        if not mic.get("name"):return
        for k,v in info.get("sources",{}).items():
            is_rain=(k=="rain" or k.startswith("rain:ch")) and isinstance(v.get("referenceEndRainNs"),int)
            if is_rain:
                if not v.get("nativeTimingShadowAgreement"):continue
                v=dict(v);v["correlation"]=min(v.get("correlation",0),v.get("nativeTimingShadowCorrelation",0));v["competingPeak"]=v.get("nativeTimingShadowCompetingPeak",1);v["lastMatchAgeMs"]=v.get("nativeTimingShadowLastMatchAgeMs",9999);v["lastAlignmentSample"]=v.get("nativeTimingShadowLastMatchSample");v["alignmentConfirmations"]=min(v.get("alignmentConfirmations",0),v.get("nativeTimingShadowConfirmations",0))
            if v.get("mode")!="aligned" or not v.get("referenceVerified") or v.get("alignmentConfirmations",0)<3 or v.get("correlation",0)<(.31 if is_rain else .4) or (v.get("lastMatchAgeMs") is None or v["lastMatchAgeMs"]>400):continue
            match=v.get("lastAlignmentSample")
            if not isinstance(match,int) or self.last.get(k)==match:continue
            # A moving / ambiguous route never updates a persisted estimate.
            margin=v.get("correlation",0)-v.get("competingPeak",1)
            if margin<.08:continue
            gen=v.get("referenceGeneration");end=v.get("referenceEndSampleIndex");uid=v.get("endpointUid")
            if gen!=v.get("referenceAnchorGeneration") or not isinstance(end,int) or not uid:continue
            if isinstance(v.get("referenceEndQpcNs"),int) and adc_valid:
                ref=local_qpc_wall_anchor();u=ref.uncertaintyMs;utc=ref.to_utc_ms(v["referenceEndQpcNs"],"same-box-qpc");basis="wasapi-qpc"
            elif is_rain:
                if v.get("nativeClockUncertaintyMs") is None:continue
                if time.monotonic()-self.hubAt>.5:
                    try:self.hub=json.loads(self.group.read_text(encoding="utf-8-sig"));self.hubAt=time.monotonic()
                    except (OSError,ValueError):self.hub=None
                if not self.hub:continue
                d=next((d for d in self.hub.get("devices",[]) if d.get("id")=="rain-speaker"),{});clk=d.get("actual",{}).get("clock",{})
                if not clk.get("synced") or abs(frame_end_ms-self.hub["at"])>1500 or abs(float(clk.get("driftPpm",9999)))>1000:continue
                local=v["referenceEndRainNs"]/1e6;hub=clk["hub"]+(local-clk["local"])/clk["slope"]
                utc=self.hub["at"]+hub-self.hub["hubTimeMs"];u=float(clk.get("uncertaintyMs",999))+float(v["nativeClockUncertaintyMs"])+1.;basis="rain-native-signed-monitor-to-hub"
            elif not adc_valid:continue
            elif isinstance(v.get("referenceEndHubNs"),int):
                if time.monotonic()-self.hubAt>.5:
                    try:self.hub=json.loads(self.group.read_text(encoding="utf-8-sig"));self.hubAt=time.monotonic()
                    except (OSError,ValueError):self.hub=None
                if not self.hub:continue
                d=next((d for d in self.hub.get("devices",[]) if d.get("id")==k),{});clk=d.get("actual",{}).get("clock",{})
                if not clk.get("synced") or abs(frame_end_ms-self.hub["at"])>1500:continue
                u=float(clk.get("uncertaintyMs",999))+1.;utc=self.hub["at"]+v["referenceEndHubNs"]/1e6-self.hub["hubTimeMs"];basis="native-renderer-to-hub"
            else:continue
            # PortAudio callback clock mapping is an estimate, not measured absolute ADC latency.
            u+=1. if adc_valid else 2.
            if utc is None or not math.isfinite(u) or u>(10 if is_rain else 3):continue
            path_epoch=uid+"|"+mic_id+"|"+("adc" if adc_valid else "callback")
            a=ReferenceAnchor(k,uid,basis,gen,end,utc,u)
            keys=(k,uid,mic_id,basis,path_epoch)
            self.last[k]=match
            if is_rain:
                # Never transfer stale sample indexes across stream generations.
                identity=(*keys,gen)
                if self.rain_identity!=identity:self.rain_recent.clear();self.rain_identity=identity
                delay=delay_from_verified_alignment(a,v["micSampleCount"],adc_end_ms,v["offset"])
                if not math.isfinite(delay) or not -50<=delay<=1200:continue
                old=self.results.get(k)
                if old and abs(delay-old["delayMs"])>max(10,3*old["uncertaintyMs"]):
                    self.rain_recent.clear();self.results.pop(k,None)
                self.rain_recent.append((delay,u))
                if len(self.rain_recent)>=5:
                    med=median(x for x,y in self.rain_recent);spread=max(abs(x-med)for x,y in self.rain_recent);unc=spread+max(y for x,y in self.rain_recent)
                    if spread<=3 and unc<=12:
                        self.results[k]={"sourceId":k,"endpointUid":uid,"micId":mic_id,"clockBasis":basis,"pathEpoch":path_epoch,"delayMs":med,"uncertaintyMs":unc,"verifiedMatches":len(self.rain_recent),"observedUtcMs":frame_end_ms,"referenceGeneration":gen,"leadSamples":v.get("leadSamples"),"verifiedForWarmSeed":unc<=5 and adc_valid,"verifiedForSearchPrior":True,"micClockBasis":"PortAudio ADC" if adc_valid else "callback wall estimate","clockProvenance":"Repeated unique alignment corroborated by independent shadow; signed native monitor timing estimated; not measured speaker emission or distance"}
            else:
                if k not in self.learners or self.learners[k].keys!=keys:self.learners[k]=DelayLearner(*keys)
                l=self.learners[k]
                prior=l.observe(a,v["micSampleCount"],adc_end_ms,v["offset"],v["correlation"],margin)
                if prior:
                    self.results[k]={**asdict(prior),"verifiedForWarmSeed":True,"clockProvenance":"PortAudio ADC/current time mapped to callback UTC; reference native anchor; effective delay estimate, not ground-truth acoustic distance","leadSamples":v.get("leadSamples"),"referenceGeneration":gen}
                elif l.prior is None:self.results.pop(k,None)
            try:
                t=self.path.with_suffix(".tmp");t.write_text(json.dumps({"schema":1,"at":time.time()*1000,"paths":self.results},allow_nan=False),encoding="utf-8");os.replace(t,self.path)
            except (OSError,ValueError):pass
