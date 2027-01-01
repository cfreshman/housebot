"""Independent local WASAPI loopback reference for an enrolled render endpoint.
No capture on import. Native device sample positions and QPC clock metadata are
preserved; no fallback to default render or microphone. PCM is RAM-only.
"""
import json,struct,subprocess,threading,time
from pathlib import Path
import numpy as np
from aec_realtime import ReferenceBuffer,ROOT,FRAME,RATE
from aec_stream_resample_candidate import CausalPCM16
from aec_reference_block_clock_candidate import ReferenceBlockClock,local_qpc_wall_anchor
PACKET=struct.Struct("<QQII")
IDLE_RENDER=0x80000000;IDLE_REVOKE=0x80000001
class RenderIdleWitness:
    """Typed native idle observations, never PCM or a native sample anchor."""
    def __init__(self):self.lock=threading.Lock();self.changed=threading.Condition(self.lock);self.serial=0;self.span=None;self.counts={};self.last_check={}
    def revoke(self):
        with self.changed:self.span=None;self.serial+=1;self.changed.notify_all()
    def observe(self,start100ns,end100ns):
        now=time.perf_counter_ns();start=start100ns*100;end=end100ns*100
        if not 0<start<=end<=now or now-end>500_000_000:
            self.revoke();return
        with self.changed:self.span=(start,end);self.serial+=1;self.changed.notify_all()
    def _result(self,reason,**numeric):
        with self.lock:
            self.counts[reason]=self.counts.get(reason,0)+1
            self.last_check={"reason":reason,**numeric}
        return reason=="covered"
    def diagnostic(self):
        with self.lock:return {"counts":dict(self.counts),"last":dict(self.last_check)}
    def wait_for_frame(self,frame_end_utc_ms,deadline_ns,allowed):
        """Wait only for the next real observation of this same captured frame."""
        while allowed():
            with self.lock:seen=self.serial
            if self.covers(frame_end_utc_ms):return bool(allowed())
            with self.changed:
                if self.last_check.get("reason")!="frame-after-witness":return False
                remaining=(deadline_ns-time.perf_counter_ns())/1e9
                if remaining<=0:return False
                if self.serial==seen:self.changed.wait(remaining)
        return False
    def covers(self,frame_end_utc_ms):
        if not isinstance(frame_end_utc_ms,(int,float)) or not np.isfinite(frame_end_utc_ms):return self._result("capture-time-unavailable")
        with self.lock:span=self.span
        if span is None:return self._result("native-idle-unavailable")
        start,end=span
        age=round((time.perf_counter_ns()-end)/1e6,3)
        span_ms=round((end-start)/1e6,3)
        if age>500:return self._result("heartbeat-stale",ageMs=age,spanMs=span_ms)
        anchor=local_qpc_wall_anchor()
        lo=anchor.to_utc_ms(start,"same-box-qpc");hi=anchor.to_utc_ms(end,"same-box-qpc")
        if lo is None or hi is None:return self._result("clock-unavailable",ageMs=age,spanMs=span_ms)
        metrics={"ageMs":age,"spanMs":span_ms,"framePastStartMs":round(frame_end_utc_ms-lo,3),"frameAfterEndMs":round(frame_end_utc_ms-hi,3),"clockUncertaintyMs":round(anchor.uncertaintyMs,3)}
        if lo+anchor.uncertaintyMs>frame_end_utc_ms-2000:return self._result("idle-history-short",**metrics)
        if frame_end_utc_ms>hi-anchor.uncertaintyMs:return self._result("frame-after-witness",**metrics)
        return self._result("covered",**metrics)

LEGACY_EXE=ROOT/"work"/"WindowsPlaybackReference-parent-lease-candidate"/"bin"/"Release"/"net9.0"/"WindowsPlaybackReference.exe"
IDLE_EXE=ROOT/"work"/"WindowsPlaybackReference-idle-v1"/"bin"/"Release"/"net9.0"/"WindowsPlaybackReference.exe"
EXE=IDLE_EXE if IDLE_EXE.is_file() else LEGACY_EXE

def validate_header(h,uid):
    if not isinstance(h,dict) or h.get("type")!="physical-playback-pcm" or h.get("source")!="wasapi-loopback" or h.get("format")!="f32le":
        raise ValueError("unexpected physical render reference header")
    if not isinstance(h.get("endpointUid"),str) or h["endpointUid"].casefold()!=uid.casefold():
        raise ValueError("physical endpoint changed")
    rate=h.get("rate");channels=h.get("channels")
    if type(rate) is not int or not 8000<=rate<=192000 or rate*FRAME%RATE or type(channels) is not int or not 1<=channels<=8:
        raise ValueError("unsupported native PCM shape")
    return rate,channels

def read_exact(stream,n):
    chunks=[];left=n
    while left:
        b=stream.read(left)
        if not b:return None
        chunks.append(b);left-=len(b)
    return b"".join(chunks)

class PacketDecoder:
    """Separate each native render channel; exact sample-count rational conversion."""
    def __init__(self,rate,channels):
        self.rate=rate;self.channels=channels;self.native_block=rate*FRAME//RATE
        self.total_native=0;self.reset()
    def reset(self):
        self.converters=[CausalPCM16(self.rate) for _ in range(self.channels)]
        self.pending=np.zeros((0,self.channels),dtype=np.float32);self.expected_pos=None
        c=self.converters[0];delay=0 if c.h is None else round((len(c.h)-1)/(2*c.down)*1e9/RATE);self.clock=ReferenceBlockClock(self.rate,self.native_block,delay)
    def push(self,device_pos,qpc,flags,pcm):
        if pcm.ndim!=2 or pcm.shape[1]!=self.channels or not len(pcm) or not np.all(np.isfinite(pcm)):
            raise ValueError("invalid native group PCM")
        discontinuity=bool(flags&5) or self.expected_pos is not None and device_pos!=self.expected_pos
        if discontinuity:self.reset()
        anchors=self.clock.push(qpc*100,len(pcm),discontinuity=discontinuity,valid=qpc>0 and not bool(flags&4));self.expected_pos=device_pos+len(pcm);self.total_native+=len(pcm)
        self.pending=np.concatenate((self.pending,pcm))
        chunks=[]
        while len(self.pending)>=self.native_block:
            x=self.pending[:self.native_block];self.pending=self.pending[self.native_block:]
            chunks.append(tuple(c.process(x[:,i]) for i,c in enumerate(self.converters)))
        if len(anchors)!=len(chunks):raise RuntimeError("WASAPI reference clock/block mismatch")
        return discontinuity,list(zip(chunks,anchors))

class ChannelReference(ReferenceBuffer):
    def __init__(self,source,endpoint_uid,channel,header):
        super().__init__()
        self.sourceId=source;self.endpointUid=endpoint_uid;self.channel=channel;self.nativeHeader=header
        self.stage="starting";self.failure=None;self.verified=False
        self.received_frames_total=0;self.nonzero_frames_total=0;self.last_nonzero=0.
        self.referenceAnchor=None;self.sourceDevicePositionFrames=None;self.sourceQpcPosition100ns=None;self.sourceFlags=None
        self.alignment_method="multiband";self.adaptive_lead=True;self.idle_witness=RenderIdleWitness()
    def metadata(self):
        a=self.referenceAnchor;valid=a is not None and a[0]==self.generation
        return {"referenceEndQpcNs":a[2] if valid else None,"referenceEndSampleIndex":a[1] if valid else None,"referenceAnchorGeneration":a[0] if valid else None,"sourceId":self.sourceId,"endpointUid":self.endpointUid,"channel":self.channel,
                "nativeRate":self.nativeHeader.get("rate"),"nativeChannels":self.nativeHeader.get("channels"),
                "nativeSubtype":self.nativeHeader.get("nativeSubtype"),"channelMask":self.nativeHeader.get("channelMask"),
                "sourceDevicePositionFrames":self.sourceDevicePositionFrames,"sourceQpcPosition100ns":self.sourceQpcPosition100ns,
                "sourceFlags":self.sourceFlags,"sourceClockBasis":self.nativeHeader.get("clockBasis")}

class PhysicalEndpointReference:
    def __init__(self,uid,source_id,exe=None):
        if not isinstance(uid,str) or not uid or not isinstance(source_id,str) or not source_id:raise ValueError("enrolled endpoint/source identity required")
        self.uid=uid;self.source_id=source_id;self.exe=Path(exe or EXE);self.closed=False;self.proc=None
        try:
            raw=subprocess.check_output([str(self.exe),"describe","--device-uid",uid],stdin=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL,timeout=8,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except (OSError,subprocess.SubprocessError) as e:
            raise RuntimeError("enrolled render endpoint discovery failed") from e
        h=json.loads(raw);self.rate,self.channels=validate_header(h,uid)
        self.refs={f"{source_id}:ch{i+1}":ChannelReference(source_id,uid,i+1,h) for i in range(self.channels)}
        self.thread=threading.Thread(target=self._run,daemon=True,name="physical-wasapi-reference");self.thread.start()
    def _stage(self,stage,failure=None):
        for r in self.refs.values():r.stage=stage;r.failure=failure
    def _reset(self):
        for r in self.refs.values():r.discontinuity();r.verified=False;r.idle_witness.revoke()
    def _run(self):
        while not self.closed:
            try:
                self._stage("connecting")
                p=subprocess.Popen([str(self.exe),"capture","--device-uid",self.uid,"--parent-lease-stdin"],stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                self.proc=p
                h=json.loads(p.stdout.readline(2048));rate,channels=validate_header(h,self.uid)
                if rate!=self.rate or channels!=self.channels:raise ValueError("physical endpoint native layout changed")
                decoder=PacketDecoder(rate,channels);self._reset();self._stage("stream")
                while not self.closed:
                    b=read_exact(p.stdout,PACKET.size)
                    if b is None:break
                    device_pos,qpc,n,flags=PACKET.unpack(b)
                    if n==0 and flags==IDLE_RENDER and h.get("idleControlProtocol")=="wasapi-render-idle-qpc-v1":
                        for r in self.refs.values():r.idle_witness.observe(device_pos,qpc)
                        continue
                    if n==0 and flags==IDLE_REVOKE and h.get("idleControlProtocol")=="wasapi-render-idle-qpc-v1":
                        for r in self.refs.values():r.idle_witness.revoke()
                        continue
                    for r in self.refs.values():r.idle_witness.revoke()
                    if not 0<n<=2*rate:raise ValueError("invalid native packet count")
                    b=read_exact(p.stdout,4*n*channels)
                    if b is None:raise ValueError("truncated native PCM packet")
                    pcm=np.frombuffer(b,dtype="<f4").reshape(n,channels)
                    discontinuity,chunks=decoder.push(device_pos,qpc,flags,pcm)
                    if discontinuity:self._reset()
                    for r in self.refs.values():
                        r.sourceDevicePositionFrames=device_pos;r.sourceQpcPosition100ns=qpc;r.sourceFlags=flags
                    for blocks,anchor in chunks:
                        for r,y in zip(self.refs.values(),blocks):
                            # This explicit, verified local WASAPI packet is
                            # trusted even if its native digital content is zero.
                            r.verified=True;r.received_frames_total+=1
                            if np.max(np.abs(y.astype(np.int32)))>12:r.nonzero_frames_total+=1;r.last_nonzero=time.monotonic()
                            r.append(y);r.referenceAnchor=(r.generation,r.end,anchor) if anchor is not None else None
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:
                self._stage("unavailable",type(e).__name__)
            finally:
                p=self.proc;self.proc=None
                if p:
                    if p.stdin:p.stdin.close()
                    if p.poll() is None:
                        try:p.wait(timeout=.25)
                        except subprocess.TimeoutExpired:p.terminate()
                self._reset()
                if not self.closed:self._stage("reconnecting",next(iter(self.refs.values())).failure)
            if not self.closed:time.sleep(1)
    def close(self):
        self.closed=True
        if self.proc and self.proc.stdin:
            try:self.proc.stdin.close()
            except OSError:pass
