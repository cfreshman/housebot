"""Actual wake-loop integration, inactive unless exact owner-local call admission.
No independent microphone capture. Selected mic identity is local metadata only.
"""
import hashlib,json,os,secrets,time,threading
from pathlib import Path
from collections import OrderedDict
from intercom_host_pcm_lane_integrated_candidate import IntercomHostLane,FRAME
from intercom_host_pipe_integrated_candidate import HostIntercomPipe
from intercom_call_reference_bank_candidate import IntercomCallReferenceBank
from selective_intercom_aec_candidate import AlignedStem
class IntercomRawHook:
    def __init__(self,root,device):
        self.root=Path(root);cfg=json.loads((self.root/"intercom-host.json").read_text(encoding="utf-8-sig"))
        if cfg.get("enabled") is not True:raise ValueError("disabled")
        self.mic_id="pc-mic-"+hashlib.sha256(json.dumps(device,sort_keys=True).encode()).hexdigest()[:24];self.generation=secrets.randbits(31);self.label=device["name"];self.count=0;self.last_status=0
        self.bank=IntercomCallReferenceBank(cfg.get("callReferenceDestinations",{}));self.physical=cfg.get("physicalReferenceBindings",{});self.snapshots=OrderedDict();self.lock=threading.Lock()
        self.pipe=HostIntercomPipe(cfg["endpoint"],Path(cfg["tokenFile"]).read_text(encoding="utf-8-sig").strip(),self.bank.offer)
        self.lane=IntercomHostLane(self.pipe.current,self._align,self.pipe.publish)
    def _align(self,a,start,end,adc,raw):
        destinations,refs=self.bank.aligned(a,start,end,adc,raw)
        with self.lock:physical=self.snapshots.pop(start,None)
        if a.mode!="all-known" or not physical:return destinations,refs
        far,sources=physical
        for k,info in sources.items():
            if info.get("mode")=="inactive":continue
            binding=self.physical.get(k)
            dest=binding.get("destinationId") if binding else "unmapped:"+k
            d=destinations.setdefault(dest,{"callActive":False,"knownPlaybackActive":True,"referenceBindings":{}});d["knownPlaybackActive"]=True
            if not binding:continue
            role="whole-physical";bundle=binding.get("bundleId")
            d["referenceBindings"][k]={"role":role,"clockBasis":"existing-native-acoustic-alignment","bundleId":bundle}
            if info.get("mode") not in ("aligned","silent-reference") or not info.get("referenceVerified"):continue
            generation=info.get("referenceGeneration");offset=info.get("offset",info.get("heldOffset"))
            if not isinstance(generation,int) or not isinstance(offset,int):continue
            refs.append(AlignedStem(dest,k,role,None,a.mic_id,a.mic_generation,start,generation,offset,"existing-native-acoustic-alignment",True,info["mode"]=="silent-reference",far.get(k),bundle))
        return destinations,refs
    def offer(self,raw,end,adc,aec):
        start=self.count;self.count+=len(raw)
        now=time.time()*1000
        if now-self.last_status>=1000:
            self.last_status=now;path=self.root/"intercom-host-mic-status.json";tmp=path.with_suffix(".tmp")
            try:tmp.write_text(json.dumps({"ready":True,"id":self.mic_id,"generation":self.generation,"label":self.label,"at":now}));os.replace(tmp,path)
            except OSError:pass
        a=self.pipe.current()
        if not a or a.mic_id!=self.mic_id or a.mic_generation!=self.generation:return
        snap=getattr(aec,"intercom_frame",None)
        if a.mode=="all-known" and snap and snap[0]==end:
            with self.lock:
                self.snapshots[start]=(snap[1],snap[2])
                while len(self.snapshots)>2:self.snapshots.popitem(last=False)
        self.lane.offer(raw,start,end,adc,self.mic_id,self.generation)
    def close(self):
        self.lane.close();self.pipe.close();self.bank.close()
