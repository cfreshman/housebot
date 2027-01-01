"""One pinned physical stereo monitor, two aligned 16k far reference channels.
Source-only candidate. No capture at import; start=False is the offline test path.
The Pulse server resamples both native 44.1k channels together to 16k, one frame
index and signed timing estimate. No independent channel clocks or mono fold.
"""
import json, os, re, struct, subprocess, time, threading, io
from pathlib import Path
from collections import deque
import numpy as np
from aec_realtime import ReferenceBuffer, ROOT, FRAME, RATE
from aec_rain_timed_reference_candidate import packet_anchor, exact_read

PACKET=struct.Struct("<QQIIqIIqqQQ")
HELPER="~/housebot-group-speaker/rain-physical-reference-stereo-timed-transport-receipt.py"
class TransportTiming:
    """Numeric sender/receiver cadence, independent monotonic epochs; no PCM."""
    def __init__(self):self.reset()
    def reset(self):self.prior=None;self.last=None;self.history=deque(maxlen=96)
    def observe(self,index,frames,emitted,prev_flush,received,reader=None):
        if not (type(emitted) is int and emitted>0 and type(prev_flush) is int and prev_flush>=0 and type(received) is int and received>0):
            self.reset();return
        prior=self.prior;self.prior=(index,frames,emitted,received)
        if prior is None:return
        old_i,old_frames,old_e,old_r=prior
        if old_i+old_frames!=index or emitted<=old_e or received<old_r:self.reset();self.prior=(index,frames,emitted,received);return
        sender=(emitted-old_e)/1e6;recv=(received-old_r)/1e6;expected=old_frames*1000/RATE;flush=prev_flush/1e6
        # Diagnostic classification only, not eligibility or audio processing.
        reader=reader or {};prior_ingest=float(reader.get('priorIngestMs',0.));read_wait=float(reader.get('readWaitMs',0.))
        late=recv>max(160.,2*expected)
        why=("sender-flush-blocked" if sender>max(160.,2*expected) and flush>expected
             else "sender-read-or-scheduling" if sender>max(160.,2*expected)
             else "reader-processing-or-lock" if prior_ingest>expected
             else "transport-or-receiver-delayed") if late else "normal"
        self.last={"sampleIndex":index,"expectedMs":expected,"senderGapMs":sender,"receiverGapMs":recv,
          "previousFlushMs":flush,"deliveryGapExcessMs":recv-sender,"priorIngestMs":prior_ingest,"readWaitMs":read_wait,"classification":why}
        self.history.append(self.last)
    def status(self):
        h=list(self.history);return {"last":self.last,"samples":len(h),
              "maxReceiverGapMs":max((x["receiverGapMs"] for x in h),default=0.),
              "maxSenderGapMs":max((x["senderGapMs"] for x in h),default=0.),
              "maxPreviousFlushMs":max((x["previousFlushMs"] for x in h),default=0.),
              "maxPriorIngestMs":max((x["priorIngestMs"] for x in h),default=0.),"maxReadWaitMs":max((x["readWaitMs"] for x in h),default=0.),
              "lateCounts":{k:sum(x["classification"]==k for x in h) for k in ("sender-flush-blocked","sender-read-or-scheduling","reader-processing-or-lock","transport-or-receiver-delayed")}}
class RainChannel(ReferenceBuffer):
    def __init__(self,parent,index):
        super().__init__(); self.parent=parent; self.index=index
        self.lock=parent.lock; self.endpoint=parent.endpoint
        self.source_id=f"rain:ch{index+1}"; self.received_frames_total=0
        self.nonzero_frames_total=0; self.last_nonzero=0.
    @property
    def verified(self):return self.parent.verified
    @property
    def stage(self):return self.parent.stage
    @property
    def failure(self):return self.parent.failure
    def metadata(self):
        return {**self.parent.metadata(),"sourceId":self.source_id,
                "physicalChannel":["front-left","front-right"][self.index]}
    def close(self):self.parent.close()

class TimedStereoRainReference:
    def __init__(self,endpoint_uid,helper_path=HELPER,*,start=True):
        if not re.fullmatch(r"bluez_output\.[A-Za-z0-9_.:-]+",endpoint_uid):raise ValueError("enrolled physical endpoint required")
        if helper_path!=HELPER:raise ValueError("exact preinstalled helper required")
        self.endpoint=endpoint_uid;self.monitor=endpoint_uid+".monitor";self.helper=helper_path
        self.lock=threading.RLock();self.closed=False;self.proc=None;self.stage="starting"
        self.failure=None;self.verified=False;self.anchor=None;self.clock_pairs=deque(maxlen=96)
        self.channels=tuple(RainChannel(self,i) for i in range(2))
        self.refs={c.source_id:c for c in self.channels};self.expected=None
        self.pending=np.empty((0,2),dtype="<i2");self.transportTiming=TransportTiming();self.fit_cache=None;self.sample_rate_pairs=deque(maxlen=768);self.sample_rate_cache=None
        if start:
            self.thread=threading.Thread(target=self._run,daemon=True,name="rain-stereo-timed-reference")
            self.thread.start()
    def discontinuity(self):
        with self.lock:
            for c in self.channels:c.discontinuity()
            self.anchor=None;self.clock_pairs.clear();self.transportTiming.reset();self.fit_cache=None;self.sample_rate_pairs.clear();self.sample_rate_cache=None
            self.pending=np.empty((0,2),dtype="<i2");self.expected=None
    def begin(self,h):
        if (h.get("type"),h.get("endpointUid"),h.get("rate"),h.get("channels"),h.get("channelMap"),h.get("format"),h.get("packet"))!=("rain-physical-monitor-stereo-timed",self.monitor,RATE,2,["front-left","front-right"],"s16le","<QQIIqIIqqQQ"):
            raise ValueError("native stereo reference identity/header mismatch")
        with self.lock:
            self.discontinuity();self.verified=True;self.stage="stream";self.failure=None
    def ingest(self,hdr,payload,reader=None):
        start,index,frames,fl,signed,age,span,ri,wi,emitted,prev_flush=PACKET.unpack(hdr);received=reader.get("receivedNs") if reader else time.perf_counter_ns()
        if not(1<=frames<=RATE*2) or fl&~3 or len(payload)!=frames*4:raise ValueError("invalid stereo reference packet")
        data=np.frombuffer(payload,dtype="<i2").reshape(frames,2)
        meta=packet_anchor(index,frames,start,fl,signed,age,span,ri,wi)
        with self.lock:
            if not self.verified:raise ValueError("unverified source")
            if meta["discontinuity"] or (self.expected is not None and index!=self.expected):self.discontinuity()
            native_base=start-round(len(self.pending)*1e9/RATE) if meta["valid"] else None
            if meta["valid"]:
                self.clock_pairs.append((index,start))
                if self.sample_rate_pairs and (index<=self.sample_rate_pairs[-1][0] or start<=self.sample_rate_pairs[-1][1]):self.sample_rate_pairs.clear();self.sample_rate_cache=None
                self.sample_rate_pairs.append((index,start))
            else:self.sample_rate_pairs.clear();self.sample_rate_cache=None
            self.transportTiming.observe(index,frames,emitted,prev_flush,received,reader)
            self.pending=np.concatenate((self.pending,data));self.expected=index+frames
            while len(self.pending)>=FRAME:
                block=self.pending[:FRAME];self.pending=self.pending[FRAME:]
                # Pair append atomically, all sample indexes/generations identical.
                for i,c in enumerate(self.channels):
                    c.append(block[:,i]);c.received_frames_total+=1
                    if np.any(block[:,i]):c.nonzero_frames_total+=1;c.last_nonzero=time.monotonic()
                stamp=time.monotonic()
                for c in self.channels:c.last=stamp
                if native_base is not None:
                    native_base+=round(FRAME*1e9/RATE)
                    self.anchor={**meta,"referenceEndRainNs":native_base,
                        "referenceEndSampleIndex":self.channels[0].end,"referenceAnchorGeneration":self.channels[0].generation}
                else:self.anchor=None
    def _run(self):
        flags=getattr(subprocess,"CREATE_NO_WINDOW",0)
        while not self.closed:
            try:
                self.stage="config";node=str(Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"nodejs"/"node.exe")
                if not Path(node).is_file():node="node"
                cfg=json.loads(subprocess.check_output([node,"--input-type=module","-e","import {machine as m} from './config/machines.mjs';console.log(JSON.stringify({target:m.mediaPiSshTarget,pin:m.mediaPiPinnedHost}))"],cwd=ROOT,creationflags=flags,stdin=subprocess.DEVNULL,timeout=8))
                exe=str(Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"OpenSSH"/"ssh.exe")
                if not Path(exe).is_file():exe="ssh"
                ssh=[exe,"-n","-T","-o","BatchMode=yes","-o","ConnectTimeout=5","-o","StrictHostKeyChecking=yes","-o","HostKeyAlias="+cfg["pin"],cfg["target"]]
                self.stage="connecting"
                p=subprocess.Popen(ssh+["python3 -B "+self.helper+" --capture --device "+self.monitor],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,creationflags=flags,bufsize=0);self.proc=p
                stream=io.BufferedReader(p.stdout,buffer_size=16384);self.begin(json.loads(stream.readline(2048)));prior_ingest=0.
                while not self.closed:
                    read_start=time.perf_counter_ns();hdr=exact_read(stream,PACKET.size)
                    if hdr is None:break
                    frames=PACKET.unpack(hdr)[2]
                    if not 1<=frames<=RATE*2:raise ValueError("invalid frame count")
                    payload=exact_read(stream,frames*4)
                    if payload is None:break
                    received=time.perf_counter_ns();self.ingest(hdr,payload,{"receivedNs":received,"readWaitMs":(received-read_start)/1e6,"priorIngestMs":prior_ingest});prior_ingest=(time.perf_counter_ns()-received)/1e6
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError)as e:self.failure=type(e).__name__
            finally:
                with self.lock:
                    self.verified=False;self.stage="unavailable";self.discontinuity()
                p=self.proc;self.proc=None
                if p and p.poll() is None:p.terminate()
            if not self.closed:time.sleep(1)
    def metadata(self):
        # Never hold the shared acquisition lock across a numerical fit.
        # One cached fit serves both stereo channels for the same anchor.
        with self.lock:
            pairs=np.asarray(list(self.clock_pairs),dtype=np.float64);a=dict(self.anchor or {})
            gen=self.channels[0].generation;timing=self.transportTiming.status()
            key=(gen,a.get("referenceEndSampleIndex"));cached=self.fit_cache
            rcache=self.sample_rate_cache;now=time.monotonic()
            rate_pairs=list(self.sample_rate_pairs) if not rcache or rcache[0]!=gen or now-rcache[1]>=1. else None
        if cached and cached[0]==key:unc,drift=cached[1:]
        else:
            unc=None;drift=None
            if len(pairs)>=20:
                x=(pairs[:,0]-pairs[0,0])*1000/RATE;y=(pairs[:,1]-pairs[0,1])/1e6
                if np.ptp(x)>0:
                    fit=np.polyfit(x,y,1);unc=float(max(abs(y-np.polyval(fit,x))))+.5;drift=float((fit[0]-1)*1e6)
            self.fit_cache=(key,unc,drift)
        if rate_pairs is not None:
            try:
                from shared_sample_clock_evidence import rate_evidence
                if rate_pairs:
                    i0,t0=rate_pairs[0];rate_proof=rate_evidence([((t-t0)/1e9,i-i0) for i,t in rate_pairs],RATE)
                else:rate_proof={"state":"unavailable"}
            except Exception as e:rate_proof={"state":"unavailable","diagnosticError":type(e).__name__}
            self.sample_rate_cache=(gen,now,rate_proof)
        else:rate_proof=rcache[2]
        # Additive long-window evidence; legacy rate, signed timing, reference
        # eligibility, native PCM and transport are unchanged.
        return {"endpointUid":self.endpoint,"sourceClockBasis":"native signed Pulse stereo monitor latency estimate; not acoustic emission","nativeClockUncertaintyMs":unc,"nativeClockDriftPpm":drift,"referencePairGeneration":gen,"referenceTransportTiming":timing,"nativeSampleRateEvidence":{**rate_proof,"referencePairGeneration":gen,"basis":"signed native monitor sample index and native monotonic anchor"},**a}
    def close(self):
        if self.closed:return
        self.closed=True
        if self.proc and self.proc.poll() is None:self.proc.terminate()
