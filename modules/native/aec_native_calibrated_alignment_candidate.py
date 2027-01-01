"""Only current-process, actual quiet calibration may initialize native offset.
Never initializes echo coefficients. Known delay persists across verified silence;
normal correlation remains authoritative if the physical path subsequently moves.
"""
import time,json,math
import numpy as np
from aec_realtime import RATE
from aec_multiband_candidate import MultibandAlignment
from aec_reference_block_clock_candidate import local_qpc_wall_anchor
def calibrated_offset(path,meta,epoch,ref_generation,ref_end_utc_ms,mic_count,mic_end_utc_ms,now_ms=None):
    if not path.get("verifiedForCurrentGenerationOffset") or meta.get("referenceAnchorGeneration")!=ref_generation:return None
    if not path.get("endpointUid")or str(path["endpointUid"]).casefold()!=str(meta.get("endpointUid","")).casefold():return None
    if path.get("groupRevision")!=meta.get("groupRevision")or path.get("groupEpoch")!=meta.get("groupEpoch"):return None
    if not isinstance(meta.get("referenceEndSampleIndex"),int)or not math.isfinite(ref_end_utc_ms)or not math.isfinite(mic_end_utc_ms)or abs(mic_end_utc_ms-ref_end_utc_ms)>1500:return None
    if path.get("uncertaintyMs",999)>6 or path.get("referenceScore",0)<.65 or path.get("micScore",0)<.10:return None
    same_buffer=path.get("processEpoch")==epoch and path.get("referenceGeneration")==ref_generation
    if not same_buffer:
        # A local buffer reset is not a physical route change. A fresh native
        # clock anchor lets us rebase a recently verified effective delay,
        # never a raw index or a trained coefficient bank. Across actual
        # group/endpoint changes the prior is rejected above.
        now_ms=time.time()*1000 if now_ms is None else now_ms
        age=now_ms-path.get("observedUtcMs",0)
        if not 0<=age<=300000:return None
        if path.get("groupRevision") is None and not isinstance(meta.get("referenceEndQpcNs"),int):return None
        if path.get("groupRevision") is not None and not isinstance(meta.get("referenceEndHubNs"),int):return None
    return round(meta["referenceEndSampleIndex"]-mic_count-(ref_end_utc_ms+path["delayMs"]-mic_end_utc_ms)*RATE/1000)
class NativeCalibratedAlignment(MultibandAlignment):
    def __init__(self,ref,key,manager):
        self.key=key;self.manager=manager;self.frame_end_ms=None;self.calibration_used=None;self.hubAt=0.;self.hub=None
        super().__init__(ref)
    def set_frame_time(self,ms):self.frame_end_ms=ms
    def _reference_utc(self,meta):
        if isinstance(meta.get("referenceEndQpcNs"),int):
            return local_qpc_wall_anchor().to_utc_ms(meta["referenceEndQpcNs"],"same-box-qpc")
        if isinstance(meta.get("referenceEndHubNs"),int):
            if time.monotonic()-self.hubAt>.5:
                try:self.hub=json.loads(self.manager.group.read_text(encoding="utf-8-sig"));self.hubAt=time.monotonic()
                except (OSError,ValueError):self.hub=None
            if not self.hub or abs(self.hub["at"]-self.frame_end_ms)>1500:return None
            clock=next((d.get("actual",{}).get("clock",{}) for d in self.hub.get("devices",[]) if d.get("id")==self.key),{})
            if not clock.get("synced") or clock.get("uncertaintyMs",999)>6:return None
            return self.hub["at"]+meta["referenceEndHubNs"]/1e6-self.hub["hubTimeMs"]
        return None
    def _estimate(self):
        gen,_,_,recent,stamp=self.ref.snapshot(2*RATE)
        if gen==self.generation and self.offset is not None and getattr(self.ref,"verified",False) and len(recent)==2*RATE and time.monotonic()-stamp<.5 and np.max(abs(recent.astype(np.int32)))<=12:return
        super()._estimate()
    def prepare(self,near):
        if self.frame_end_ms is not None and self.manager and getattr(self.ref,"verified",False) and time.monotonic()-self.ref.last<.5 and (self.offset is None or self.generation!=self.ref.generation):
            p=self.manager.verified_paths.get(self.key);m=self.ref.metadata()
            if p and getattr(self.ref,"expected_active",True) is not False:
                end_utc=self._reference_utc(m)
                if end_utc is not None:
                    off=calibrated_offset(p,m,self.manager.epoch,self.ref.generation,end_utc,self.count+len(near),self.frame_end_ms)
                    if off is not None:
                        self.generation=self.ref.generation;self.offset=self.candidate=off;self.confirmed=1;self.correlation=0.;self.last_match=0;self.calibration_used={"at":self.frame_end_ms,"delayMs":p["delayMs"],"uncertaintyMs":p["uncertaintyMs"],"referenceGeneration":self.generation,"calibratedGeneration":p.get("referenceGeneration"),"bufferRebased":p.get("referenceGeneration")!=self.generation or p.get("processEpoch")!=self.manager.epoch,"offset":off}
        far,info=super().prepare(near)
        if info.get("mode")=="silent-reference" and self.offset is not None and self.generation==info.get("referenceGeneration"):
            info.update(alignmentHeld=True,offset=self.offset,leadSamples=getattr(self,"_selected_lead",960),referenceRms=0.)
        info["calibrationSeedUsed"]=self.calibration_used
        return far,info
if __name__=="__main__":
    a={"verifiedForCurrentGenerationOffset":True,"processEpoch":"live","referenceGeneration":2,"endpointUid":"speaker","groupRevision":4,"groupEpoch":"a","uncertaintyMs":3,"referenceScore":.98,"micScore":.35,"delayMs":37,"observedUtcMs":1000}
    b={"endpointUid":"speaker","referenceAnchorGeneration":2,"referenceEndSampleIndex":16000,"groupRevision":4,"groupEpoch":"a","referenceEndHubNs":1000000000}
    assert calibrated_offset(a,b,"live",2,1000,32000,1037,now_ms=2000)==-16000
    b["referenceAnchorGeneration"]=3;b["referenceEndSampleIndex"]=1600
    assert calibrated_offset(a,b,"restarted",3,1000,32000,1037,now_ms=2000)==-30400
    assert calibrated_offset(a,b,"restarted",3,1000,32000,1037,now_ms=400000)is None
    b["groupEpoch"]="moved";assert calibrated_offset(a,b,"restarted",3,1000,32000,1037,now_ms=2000)is None
    print("same physical clock route rebase across buffer/process reset; stale/actual route changes rejected")
