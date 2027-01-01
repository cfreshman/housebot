"""Candidate exact-source signed-latency monitor reader, existing pinned SSH path.
No disk PCM, no external listener. Not active until explicit wake deployment.
"""
import json,os,re,struct,subprocess,time,threading,math
from pathlib import Path
import numpy as np
from collections import deque
from aec_realtime import ReferenceBuffer,ROOT,FRAME,RATE
PACKET=struct.Struct("<QQIIqIIqq")
def packet_anchor(index,frames,start,flags,signed,age,span,read_idx,write_idx):
    # Native monitor timing is an estimate, not acoustic emission. Preserve
    # raw metadata and reject corrupted/late/stale clock independently of PCM.
    valid=bool(flags&1) and start>0 and age<250000 and span<2_000_000
    return {"valid":valid,"nativeEndNs":start+round(frames*1e9/RATE) if valid else None,"nativeIndexEnd":index+frames,
            "discontinuity":bool(flags&2),"nativeSignedLatencyUs":signed,"nativeTimingAgeUs":age,"nativeQuerySpanNs":span,
            "nativeReadIndex":read_idx,"nativeWriteIndex":write_idx}
def exact_read(f,n):
    b=bytearray()
    while len(b)<n:
        x=f.read(n-len(b))
        if not x:return None
        b.extend(x)
    return bytes(b)
class TimedRainReference(ReferenceBuffer):
    def __init__(self,endpoint_uid,helper_path="~/housebot-group-speaker/rain-physical-reference-timed.py"):
        super().__init__()
        if not re.fullmatch(r"bluez_output\.[A-Za-z0-9_.:-]+",endpoint_uid):raise ValueError("enrolled physical endpoint required")
        if helper_path!="~/housebot-group-speaker/rain-physical-reference-timed.py":raise ValueError("preinstalled exact helper path required")
        self.endpoint=endpoint_uid;self.monitor=endpoint_uid+".monitor";self.helper=helper_path;self.closed=False;self.proc=None;self.stage="starting";self.failure=None;self.anchor=None;self.verified=False
        self.clock_pairs=deque(maxlen=96);self.received_frames_total=0;self.nonzero_frames_total=0;self.last_nonzero=0.;self.thread=threading.Thread(target=self._run,daemon=True,name="rain-timed-reference");self.thread.start()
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
                self.proc=subprocess.Popen(ssh+["python3 -B "+self.helper+" --capture --device "+self.monitor],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,creationflags=flags,bufsize=0)
                p=self.proc;h=json.loads(p.stdout.readline(2048))
                if (h.get("type"),h.get("endpointUid"),h.get("rate"),h.get("channels"),h.get("format"),h.get("packet"))!=("rain-physical-monitor-timed",self.monitor,RATE,1,"s16le","<QQIIqIIqq"):raise ValueError("native reference identity/header mismatch")
                self.discontinuity();self.anchor=None;self.clock_pairs.clear();self.stage="stream";self.failure=None;self.verified=True;pending=np.empty(0,dtype="<i2");expected=None;native_base=None
                while not self.closed:
                    hdr=exact_read(p.stdout,PACKET.size)
                    if hdr is None:break
                    start,index,frames,fl,signed,age,span,ri,wi=PACKET.unpack(hdr)
                    if not(1<=frames<=RATE*2)or fl&~3:raise ValueError("invalid reference packet")
                    data=exact_read(p.stdout,frames*2)
                    if data is None:break
                    meta=packet_anchor(index,frames,start,fl,signed,age,span,ri,wi)
                    if meta["discontinuity"] or expected is not None and index!=expected:
                        self.discontinuity();self.anchor=None;self.clock_pairs.clear();pending=np.empty(0,dtype="<i2");native_base=None
                    native_base=start-round((len(pending))*1e9/RATE) if meta["valid"] else None
                    if meta["valid"]:self.clock_pairs.append((index,start))
                    pending=np.concatenate((pending,np.frombuffer(data,dtype="<i2")));expected=index+frames
                    while len(pending)>=FRAME:
                        block=pending[:FRAME].copy();pending=pending[FRAME:];self.append(block);self.received_frames_total+=1
                        if np.any(block):self.nonzero_frames_total+=1;self.last_nonzero=time.monotonic()
                        if native_base is not None:
                            native_base+=round(FRAME*1e9/RATE);self.anchor={**meta,"referenceEndRainNs":native_base,"referenceEndSampleIndex":self.end,"referenceAnchorGeneration":self.generation}
                        else:self.anchor=None
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError)as e:self.failure=type(e).__name__
            finally:
                self.verified=False;self.stage="unavailable";p=self.proc;self.proc=None;self.anchor=None
                if p and p.poll() is None:p.terminate()
                self.discontinuity()
            if not self.closed:time.sleep(1)
    def metadata(self):
        a=self.anchor or {}
        # Numeric-only residual fit estimates actual observed anchor jitter; no
        # assumption that the monitor timestamp equals loudspeaker emission.
        pairs=np.asarray(list(self.clock_pairs),dtype=np.float64)
        unc=None
        if len(pairs)>=20:
            x=(pairs[:,0]-pairs[0,0])*1000/RATE;y=(pairs[:,1]-pairs[0,1])/1e6
            fit=np.polyfit(x,y,1);res=y-np.polyval(fit,x);unc=float(max(abs(res)))+.5
        return {"endpointUid":self.endpoint,"sourceId":"rain","sourceClockBasis":"native signed Pulse monitor latency estimate; reference timing is not acoustic emission","nativeClockUncertaintyMs":unc,**a}
    def close(self):
        self.closed=True
        if self.proc and self.proc.poll() is None:self.proc.terminate()
if __name__=="__main__":
 a=packet_anchor(100,1280,1_000_000_000,1,-40000,1000,10000,5,10)
 assert a["nativeEndNs"]==1_080_000_000 and a["nativeSignedLatencyUs"]==-40000
 assert packet_anchor(100,1280,1_000_000_000,3,0,300000,10000,5,10)["nativeEndNs"] is None
 print("native packet anchor, negative latency, stale/discontinuity validation pass")
