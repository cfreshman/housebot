"""Actual wake-loop integration, inactive unless exact owner-local call admission.
No independent microphone capture. Selected mic identity is local metadata only.
"""
import hashlib,json,os,secrets,time
from pathlib import Path
from intercom_host_pcm_lane_integrated_candidate import IntercomHostLane,FRAME
from intercom_host_pipe_integrated_candidate import HostIntercomPipe
from intercom_call_reference_bank_selected_candidate import IntercomCallReferenceBank
class IntercomRawHook:
    def __init__(self,root,device):
        self.root=Path(root);cfg=json.loads((self.root/"intercom-host.json").read_text(encoding="utf-8-sig"))
        if cfg.get("enabled") is not True:raise ValueError("disabled")
        self.mic_id="pc-mic-"+hashlib.sha256(json.dumps(device,sort_keys=True).encode()).hexdigest()[:24];self.generation=secrets.randbits(31);self.label=device["name"];self.count=0;self.last_status=0;self.pc_id=self.mic_id;self.pc_label=self.label;self.source_key=("pc",);self.selected_first=None;self.clock_basis="native-adc"
        self.bank=IntercomCallReferenceBank(cfg.get("callReferenceDestinations",{}));
        self.pipe=HostIntercomPipe(cfg["endpoint"],Path(cfg["tokenFile"]).read_text(encoding="utf-8-sig").strip(),lambda a,m:self.bank.offer(a,m) if a.mode=="call-only" else None)
        self.lane=IntercomHostLane(self.pipe.current,self._align,self.pipe.publish)
    def _align(self,a,start,end,adc,raw):
        destinations,refs=self.bank.aligned(a,start,end,adc,raw)
        return destinations,refs
    def active(self):return self.pipe.current() is not None
    def select_source(self,block,label=None,transition="none"):
        key=("pc",) if block is None else (block.source,block.source_epoch,block.rtc_epoch,block.generation)
        if key!=self.source_key or transition=="discontinuity":
            self.source_key=key;self.generation=secrets.randbits(31);self.count=0;self.last_status=0
            self.mic_id=self.pc_id if block is None else block.source;self.label=self.pc_label if block is None else str(label or block.source)
            self.clock_basis="native-adc" if block is None else ("browser-capture-sample-clock" if block.quality.get("transport")=="direct-webrtc-pcm" else "rtc-decoded-receiver")
        self.selected_first=None if block is None else block.first
    def offer(self,raw,end,adc,aec,*,pink=None,pink_gained=None,pink_quality=None,gain_state=None):
        start=self.count if self.selected_first is None else self.selected_first;self.count=start+len(raw)
        if self.clock_basis!="native-adc":adc=None
        now=time.time()*1000
        if now-self.last_status>=1000:
            self.last_status=now;path=self.root/"intercom-host-mic-status.json";tmp=path.with_suffix(".tmp")
            try:tmp.write_text(json.dumps({"ready":True,"id":self.mic_id,"generation":self.generation,"label":self.label,"clockBasis":self.clock_basis,"nativeAdcVerified":self.clock_basis=="native-adc","at":now,"uplink":{"active":self.active(),"processed":self.lane.processed,"dropped":self.lane.dropped,"pinkUnavailable":self.lane.pink_unavailable,"pinkUnavailableReasons":dict(self.lane.pink_unavailable_reasons),"pinkUnavailableSources":dict(self.lane.pink_unavailable_sources)}}));os.replace(tmp,path)
            except OSError:pass
        a=self.pipe.current()
        if not a or a.mic_id!=self.mic_id or a.mic_generation!=self.generation:return
        self.lane.offer(raw,start,end,adc,self.mic_id,self.generation,pink=pink,pink_gained=pink_gained,pink_quality=pink_quality,gain_value=getattr(gain_state,"gain",1.0))
    def close(self):
        self.lane.close();self.pipe.close();self.bank.close()
