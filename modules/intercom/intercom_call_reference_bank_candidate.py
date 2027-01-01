"""Exact accepted-call browser digital references to source-specific acoustic
alignment. The timestamp is a graph estimate, never physical verification.
"""
import base64,threading,time,audioop
import numpy as np
from aec_realtime import ReferenceBuffer
from aec_multireference_native_calibration_candidate import Alignment
from selective_intercom_aec_candidate import AlignedStem
class IntercomCallReferenceBank:
    def __init__(self,destinations):
        self.destinations=dict(destinations);self.lock=threading.Lock();self.session=None;self.rows={}
    def _reset(self,session):
        for row in self.rows.values():row["alignment"].close()
        self.rows={};self.session=session
    def offer(self,a,m):
        h=m.get("meta",{});key=h.get("destinationId");src=h.get("referenceSourceId")
        if self.destinations.get(key)!=src or h.get("sessionId")!=a.session_id or h.get("epoch")!=a.epoch or h.get("physicalVerified") is not False or h.get("referenceRole")!="call-managed-graph" or h.get("format")!="f32le" or h.get("rate")!=48000 or h.get("channels")!=2:return
        ts=h.get("outputEstimateUtcMs");u=h.get("clockUncertaintyMs")
        if not isinstance(ts,(int,float)) or not isinstance(u,(int,float)) or not np.isfinite(ts) or not np.isfinite(u) or u<0 or abs(time.time()*1000-ts)>1500:return
        try:x=np.frombuffer(base64.b64decode(m["pcm"],validate=True),dtype="<f4").reshape(-1,2)
        except (ValueError,KeyError):return
        n=h.get("frames");start=h.get("startFrame");seq=h.get("sequence");rev=h.get("graphRevision")
        if n!=len(x) or not 1<=n<=512 or not isinstance(start,int) or not isinstance(seq,int) or not np.all(np.isfinite(x)):return
        with self.lock:
            session=(a.session_id,a.epoch)
            if self.session!=session:self._reset(session)
            for ch in range(2):
                k=(key,ch);row=self.rows.get(k)
                if not row or row["next"]!=start or row["seq"]+1!=seq or row["rev"]!=rev or h.get("discontinuityFrames"):
                    if row:row["alignment"].close()
                    b=ReferenceBuffer();b.verified=True;b.stage="stream";b.adaptive_lead=True
                    row={"ref":b,"alignment":Alignment(b),"next":start,"seq":seq-1,"rev":rev,"converter":None,"generation":1 if not row else row["generation"]+1};self.rows[k]=row
                v=np.rint(np.clip(x[:,ch],-1,32767/32768)*32768).astype("<i2")
                y,row["converter"]=audioop.ratecv(v.tobytes(),2,1,48000,16000,row["converter"])
                row["ref"].append(np.frombuffer(y,dtype="<i2"));row.update(next=start+n,seq=seq)
    def aligned(self,a,start,end,adc,raw):
        with self.lock:
            session=(a.session_id,a.epoch)
            if self.session!=session:self._reset(session)
            destinations={};refs=[]
            if not self.destinations:destinations["unmapped-call-output"]={"callActive":True,"knownPlaybackActive":True,"referenceBindings":{}}
            for key,src in self.destinations.items():
                bundle=src;bindings={src+":"+str(ch):{"role":"call-managed-graph","clockBasis":"browser-digital-graph-output-estimate","bundleId":bundle} for ch in range(2)}
                destinations[key]={"callActive":True,"knownPlaybackActive":a.mode=="all-known","referenceBindings":bindings}
                for ch in range(2):
                    row=self.rows.get((key,ch))
                    if not row:continue
                    far,info=row["alignment"].prepare(raw)
                    if info.get("mode") not in ("aligned","silent-reference"):continue
                    refs.append(AlignedStem(key,src+":"+str(ch),"call-managed-graph",a.session_id,a.mic_id,a.mic_generation,start,row["generation"],int(info.get("offset") or 0),"browser-digital-graph-output-estimate",True,info["mode"]=="silent-reference",far,bundle,info.get("leadSamples")))
            return destinations,refs
    def close(self):
        with self.lock:self._reset(None)
