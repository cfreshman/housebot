"""Thin adapter for existing shared voice loop; disabled until both exact
owner epoch and independent measured latency proof exist. No new service."""
import time,math,threading
from owner_epoch_receipt import OwnerEpochReceipt
from preferred_shared_source import PreferredSource
from browser_fast_preferred_engine_candidate import BrowserFastEngine,BrowserFastSubscriber,NativeReferenceClock
from aec_group_coverage_candidate import GroupCoverage
class OwnerSelectedRuntime:
    def __init__(self,cfg,refs,coverage_map,hub,*,pc_source,errors=(),notify=lambda:None,subscriber_options=None):
        self.source=cfg["sourceId"];self.label=cfg["label"]
        self.authority=OwnerEpochReceipt();self.errors=tuple(errors)
        self.latency={};self.lock=threading.Lock()
        self.route=PreferredSource(pc_source,self.source,authority=self.authority.valid,lease_deadline=self.authority.deadline,latency_proof=self.latency_proof,require_refs=self.require_refs)
        self.refs=set(refs);self.notify=notify
        self.engine=BrowserFastEngine(refs,NativeReferenceClock(hub),preferred=self.source,selected_sink=self.offer,coverage=GroupCoverage(hub,coverage_map),max_sources=1)
        self.subscriber=BrowserFastSubscriber(self.engine,cfg["subscriberTokenFile"],status_path=cfg["statusPath"],authority=self.authority,on_latency=self.observe_latency,on_disconnect=self.clear_latency,**(subscriber_options or {}))
        self.anchor=None;self.last=None;self.generation=0
    def offer(self,b):
        if self.route.offer(b):self.notify()
    def require_refs(self,b,q):
        return not self.errors and self.refs==set(q.get("sources",{})) and q.get("groupReferenceCoverage")=="complete"
    def latency_proof(self,s,e,r,g,now,quality):
        if quality.get("transport")=="direct-webrtc-pcm":
            q=quality.get("providerReceipt",{}).get("originalPacketCoverage") or {}
            bound=q.get("measuredCallbackToAecReadyUpperMs")
            if type(bound) in (int,float) and math.isfinite(bound) and bound>=0:
                return {"verified":True,"boundMs":bound,"basis":"first-observable-capture-to-aec-ready"}
            return None
        with self.lock:
            p=self.latency.get((s,e,r,g))
            return p if p and now<p["validUntilMonoMs"] else None
    def observe_latency(self,m):
        # Called only on same authenticated owner bridge control channel.
        # Numeric actual proof, not RTP RTT or decoder receipt time.
        if m.get("type")!="owner-latency-state" or m.get("sourceId")!=self.source or m.get("basis")!="independent-capture-to-owner-delivery" or m.get("verified") is not True:return False
        k=(m.get("sourceId"),m.get("sourceEpoch"),m.get("rtcEpoch"),m.get("captureGeneration"))
        n=time.monotonic()*1000;remaining=m.get("validUntilUtcMs",0)-time.time()*1000
        bound=m.get("boundMs")
        if type(k[3])is not int or not self.authority.valid(*k[:3],n) or type(bound) not in (int,float) or not math.isfinite(bound) or bound<0 or not 0<remaining<=10000:return False
        with self.lock:self.latency={k:{"verified":True,"boundMs":bound,"validUntilMonoMs":n+remaining}}
        return True
    def choose(self,*,boundary):
        d=self.route.choose(boundary=boundary)
        if d.transition!="none":self.generation+=1;self.anchor=None
        if d.block is not None:
            b=d.block
            if self.anchor is None:
                wall=time.time()*1000-(time.monotonic()*1000-b.received_ms)
                self.anchor=(b.first,wall)
            # Receiver sample timeline only. This is NOT the ADC capture time.
            end=round(self.anchor[1]+(b.first-self.anchor[0])/16)
        else:end=None
        self.last=d
        if d.block is not None and self.route.has_queued():self.notify()
        return d,end
    def clear_latency(self):
        with self.lock:self.latency.clear()
    def close(self):
        self.subscriber.close();self.route.clear()
        with self.lock:self.latency.clear()
