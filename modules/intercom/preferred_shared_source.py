"""Owner preferred microphone handoff at the existing shared voice boundary.
No transport, capture, playback, permissions, archive or speech engine here.
A route is explicit owner preference, not inferred from source labels.
"""
from dataclasses import dataclass
from collections import deque
import math,threading,time
FRAME=1280;BYTES=FRAME*2;FRAME_MS=80
@dataclass(frozen=True)
class Block:
    source:str
    source_epoch:str
    rtc_epoch:str
    generation:int
    first:int
    received_ms:float
    raw:bytes
    pink:bytes
    quality:dict
    aligned_refs:dict
    alignment_sources:dict
@dataclass(frozen=True)
class Decision:
    source:str
    block:Block|None
    transition:str
    reason:str
class PreferredSource:
    def __init__(self,pc,preferred,*,authority,latency_proof,require_refs,lease_deadline=None,now=lambda:time.monotonic()*1000):
        if not pc or not preferred or pc==preferred:raise ValueError("exact source IDs")
        self.pc=pc;self.preferred=preferred;self.authority=authority
        self.latency_proof=latency_proof;self.require_refs=require_refs;self.now=now
        self.lease_deadline=lease_deadline;self.last_media_expiry=0;self.active=pc;self.queue=deque();self.last_offered=None;self.last_output=None;self.last_block=None
        self.lock=threading.RLock();self.dropped=0;self.gap_count=0;self.skipped_before_switch=0
    def _verified(self,b,now,*,previous=None):
        q=b.quality
        if b.source!=self.preferred or not self.authority(b.source,b.source_epoch,b.rtc_epoch,now):return False
        if not b.source_epoch or not b.rtc_epoch or type(b.generation)is not int or type(b.first)is not int or b.first<0:return False
        if not isinstance(b.received_ms,(int,float))or not math.isfinite(b.received_ms)or now<b.received_ms:return False
        if len(b.raw)!=BYTES or len(b.pink)!=BYTES:return False
        if q.get("mode") not in ("cancelled","silent-reference") or q.get("referenceCoverage") not in ("complete","rain-only") or q.get("unavailableSources") or q.get("missingPhysicalGroupRenderers") or q.get("managedDigitalReferenceSources"):return False
        if not self.require_refs(b,q):return False
        if q.get("mode")=="cancelled" and (not q.get("cancelledSources") or any(k not in b.aligned_refs or k not in b.alignment_sources for k in q["cancelledSources"])):return False
        # Qualify with measured timing on acquisition and every discontinuity.
        # A missing clock exchange cannot turn contiguous authorized PCM into
        # silence. Keep the missing measurement explicitly null in provenance.
        p=self.latency_proof(b.source,b.source_epoch,b.rtc_epoch,b.generation,now,b.quality)
        if p:
            v=p.get("boundMs")
            return p.get("verified") is True and type(v) in (float,int) and math.isfinite(v) and v>=0
        if self.active!=self.preferred or not previous or q.get("transport")!="direct-webrtc-pcm":return False
        packet=q.get("providerReceipt",{}).get("originalPacketCoverage")
        return bool(packet and packet.get("measuredCallbackToAecReadyUpperMs") is None
                    and previous==(b.source_epoch,b.rtc_epoch,b.generation,b.first-FRAME))
    def offer(self,b):
        with self.lock:
            if not self._verified(b,self.now(),previous=self.last_offered):
                if b.source==self.preferred and self.active==self.preferred:
                    self.last_media_expiry=0
                return False
            ident=(b.source_epoch,b.rtc_epoch,b.generation)
            prior=self.last_offered
            if prior and prior[:3]==ident and b.first<prior[3]+FRAME:return False
            # The native mic already supplies audio until a safe transition.
            # Start at the newest qualified frame then consume every active block.
            if self.active==self.pc and self.queue:
                self.skipped_before_switch+=len(self.queue);self.queue.clear()
            self.last_offered=(*ident,b.first)
            # Snapshot the actual owner lease on media arrival. Renewing an
            # idle control channel cannot keep an absent media source active.
            self.last_media_expiry=(self.lease_deadline(b.source,b.source_epoch,b.rtc_epoch)
                                    if self.lease_deadline else b.received_ms+3*FRAME_MS)
            self.queue.append(b);self.last_block=b;return True
    def choose(self,*,boundary):
        """One decision per existing shared capture tick. Do not invent samples.
        boundary=true only for ordinary idle/quiet (no active call or utterance).
        """
        with self.lock:
            now=self.now()
            while self.queue:
                first=self.queue[0]
                if (self.active!=self.pc or now-first.received_ms<=3*FRAME_MS) and self._verified(first,now,previous=self.last_output):break
                self.queue.popleft();self.dropped+=1
            if self.active==self.pc:
                if not boundary or not self.queue:return Decision(self.pc,None,"none","pc-current")
                b=self.queue.popleft();self.active=self.preferred;self.last_output=(b.source_epoch,b.rtc_epoch,b.generation,b.first)
                return Decision(self.active,b,"source-boundary","owner-preferred-qualified")
            if not self.queue:
                self.active=self.pc;self.last_output=None;self.gap_count+=1
                return Decision(self.pc,None,"discontinuity","preferred-unavailable")
            b=self.queue.popleft();ident=(b.source_epoch,b.rtc_epoch,b.generation,b.first)
            old=self.last_output
            if old and (ident[:3]!=old[:3] or b.first!=old[3]+FRAME):
                self.gap_count+=1
                if not boundary:
                    self.active=self.pc;self.last_output=None
                    return Decision(self.pc,None,"discontinuity","preferred-epoch-or-sample-gap")
                self.last_output=ident
                return Decision(self.active,b,"discontinuity","preferred-epoch-or-sample-gap")
            self.last_output=ident
            return Decision(self.active,b,"none","preferred-contiguous")
    def has_queued(self):
        with self.lock:return bool(self.queue)
    def waiting_for_remote(self):
        with self.lock:
            # Idle heartbeat only. Never expire queued contiguous speech by age.
            last=self.last_block
            if self.active!=self.preferred or last is None:return False
            now=self.now()
            return bool((self.queue or now<self.last_media_expiry) and
                        self.authority(last.source,last.source_epoch,last.rtc_epoch,now))
    def clear(self):
        with self.lock:self.queue.clear();self.active=self.pc;self.last_output=self.last_offered=self.last_block=None
