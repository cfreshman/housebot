"""Staged additive playback-reference support: no capture launched by import.
Supply an authenticated, pinned transport command only after Mac system-audio
recording is granted; all playback PCM remains in RAM.
"""
import collections,ctypes as C,json,math,subprocess,threading,time
from pathlib import Path
import numpy as np
from scipy import signal
from aec_realtime import ReferenceBuffer, AlignedEcho, FRAME, ROOT
from speex_echo_local import RATE, Echo

class MacReference(ReferenceBuffer):
    """Reads the dedicated Mac audio-only helper over an enrolled transport."""
    def __init__(self, command):
        super().__init__()
        if not isinstance(command,(tuple,list)) or not command:raise ValueError("authenticated transport command required")
        self.command=tuple(command);self.stage="starting";self.failure=None;self.closed=False;self.proc=None
        self.verified=False
        self.thread=threading.Thread(target=self._run,daemon=True,name="mac-playback-reference");self.thread.start()
    @staticmethod
    def _read_exact(file,count):
        chunks=[];left=count
        while left:
            x=file.read(left)
            if not x:return None
            chunks.append(x);left-=len(x)
        return b"".join(chunks)
    def _run(self):
        while not self.closed:
            try:
                self.stage="connecting";self.verified=False
                p=subprocess.Popen(self.command,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                  bufsize=0,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                self.proc=p
                line=p.stdout.readline(256)
                h=json.loads(line)
                if h.get("type")!="playback-pcm" or h.get("source")!="mac-system-output" or h.get("format")!="f32le" or h.get("channels")!=1:
                    raise ValueError("unexpected playback header")
                rate=h.get("rate")
                if type(rate) is not int or not 8000<=rate<=192000 or rate*FRAME%RATE:
                    raise ValueError("unsupported native sample rate")
                count=rate*FRAME//RATE;g=math.gcd(rate,RATE)
                history=collections.deque(maxlen=3)
                self.discontinuity();self.stage="stream";self.failure=None
                while not self.closed:
                    b=self._read_exact(p.stdout,4*count)
                    if b is None:break
                    x=np.frombuffer(b,dtype="<f4")
                    if not np.all(np.isfinite(x)):raise ValueError("nonfinite PCM")
                    history.append(x.copy())
                    if len(history)!=3:continue
                    # Two neighboring 80ms blocks are ample FIR context; trim
                    # exactly one middle 80ms block at a constant rational rate.
                    z=signal.resample_poly(np.concatenate(history),RATE//g,rate//g)[FRAME:2*FRAME]
                    if len(z)!=FRAME:raise ValueError("resampling length")
                    y=np.rint(np.clip(z,-1,32767/32768)*32768).astype("<i2")
                    if np.max(np.abs(y.astype(np.int32)))>12:self.verified=True
                    self.append(y)
            except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as e:
                self.failure=type(e).__name__
            finally:
                p=self.proc;self.proc=None
                if p and p.poll() is None:p.terminate()
                self.discontinuity();self.verified=False;self.stage="disconnected"
            if not self.closed:time.sleep(1.)
    def close(self):
        self.closed=True
        if self.proc and self.proc.poll() is None:self.proc.terminate()

class MultiEcho(Echo):
    """Speex multichannel playback reference, one microphone, N far-end channels."""
    def __init__(self,channels,filter_ms=350,frame=160):
        self.frame=frame;self.channels=channels
        self.lib=C.CDLL(str(Path(__file__).resolve().parent/"aec-speexdsp-build"/"build"/"Release"/"libspeexdsp.dll"))
        ptr=C.POINTER(C.c_int16)
        self.lib.speex_echo_state_init_mc.argtypes=[C.c_int,C.c_int,C.c_int,C.c_int];self.lib.speex_echo_state_init_mc.restype=C.c_void_p
        self.lib.speex_echo_ctl.argtypes=[C.c_void_p,C.c_int,C.c_void_p];self.lib.speex_echo_ctl.restype=C.c_int
        self.lib.speex_echo_state_destroy.argtypes=[C.c_void_p]
        self.lib.speex_echo_state_reset.argtypes=[C.c_void_p]
        self.lib.speex_echo_cancellation.argtypes=[C.c_void_p,ptr,ptr,ptr]
        self.state=self.lib.speex_echo_state_init_mc(frame,int(RATE*filter_ms/1000),1,channels)
        if not self.state:raise RuntimeError("Speex multichannel init")
        sr=C.c_int(RATE)
        if self.lib.speex_echo_ctl(self.state,24,C.byref(sr))!=0:self.close();raise RuntimeError("Speex rate")
    def process(self,near,far):
        a=np.ascontiguousarray(near,dtype=np.int16)
        b=np.ascontiguousarray(far,dtype=np.int16)
        if a.ndim!=1 or b.shape!=(len(a),self.channels) or len(a)%self.frame:raise ValueError("PCM interleaved reference shape")
        out=np.empty_like(a);p=C.POINTER(C.c_int16)
        for i in range(0,len(a),self.frame):
            self.lib.speex_echo_cancellation(self.state,a[i:i+self.frame].ctypes.data_as(p),b[i:i+self.frame].ctypes.data_as(p),out[i:i+self.frame].ctypes.data_as(p))
        return out

class _NoFilter:
    def reset(self):pass
    def close(self):pass

class Alignment(AlignedEcho):
    """Independent physical/network alignment from the original unchanged mic."""
    def __init__(self,ref):
        super().__init__(ref,echo=_NoFilter())
    def prepare(self,near):
        self.count+=len(near);self.mics.append(near.copy())
        if len(self.mics)>=12 and (self.count//FRAME)%5==0:self._estimate()
        gen,_lo,end,recent,stamp=self.ref.snapshot(FRAME)
        level=recent.astype(np.float64)
        info={"mode":"unavailable","correlation":round(self.correlation,3),"referenceStage":getattr(self.ref,"stage",None),
              "referenceGeneration":gen,"referenceFailure":getattr(self.ref,"failure",None),
              "referenceSamples":end,"referenceAgeMs":round((time.monotonic()-stamp)*1000,1) if stamp else None,
              "referenceVerified":bool(getattr(self.ref,"verified",True)),
              "referenceLatestRms":round(float(np.sqrt(np.mean(level*level))),2) if len(level) else None,
              "referenceLatestPeak":round(float(np.max(np.abs(level))),2) if len(level) else None,
              "receivedFramesTotal":getattr(self.ref,"received_frames_total",None),
              "nonzeroFramesTotal":getattr(self.ref,"nonzero_frames_total",None),
              "lastNonzeroAgeMs":round((time.monotonic()-self.ref.last_nonzero)*1000,1) if getattr(self.ref,"last_nonzero",0) else None}
        if callable(getattr(self.ref,"metadata",None)):info.update(self.ref.metadata())
        if getattr(self.ref,"expected_active",True) is False:
            # This physical output only renders in the linked group. Inactive
            # membership isn't missing coverage; active with no reference is.
            info["mode"]="inactive";return None,info
        # Silence is only trustworthy if source is known working. An ungranted
        # Mac CoreAudio permission may itself look like zero-valued samples.
        if not getattr(self.ref,"verified",True):return None,info
        if self.ref.end>=2*RATE and time.monotonic()-self.ref.last<.5:
            _g,_lo,_hi,recent,_stamp=self.ref.snapshot(2*RATE)
            if len(recent)==2*RATE and np.max(np.abs(recent.astype(np.int32)))<=12:
                info["mode"]="silent-reference";return None,info
        if self.offset is None or self.ref.generation!=self.generation or time.monotonic()-self.ref.last>1:
            info["mode"]="aligning";return None,info
        base=self.count-len(near)+self.offset
        lead=960
        if getattr(self.ref,"adaptive_lead",False):
            # Local WASAPI loopback does not necessarily have a network-sized
            # 60ms lookahead. Choose the causal filter's reference lead from
            # actual buffered coverage; keep stable until generation/path
            # changes or data cannot satisfy the current lead.
            available=end-(base+len(near))
            if available<0:info["mode"]="aligning";return None,info
            key=(gen,self.offset)
            if getattr(self,"_lead_key",None)!=key:
                self._lead_key=key;self._selected_lead=max(0,min(960,((available-160)//160)*160))
            elif self._selected_lead>available:
                self._selected_lead=max(0,((available-160)//160)*160)
            lead=self._selected_lead
        start=base+lead
        far=self.ref.get(start,len(near),self.generation)
        if far is None:info["mode"]="aligning";return None,info
        info.update(mode="aligned",referenceRms=float(np.sqrt(np.mean(far.astype(float)**2))),offset=self.offset,leadSamples=lead)
        return far,info

class MultiAlignedEcho:
    """Each active render source has its own delay; joint MISO echo filter.
    Retain independent filter banks so transient Mac outages cannot erase the
    existing Rain-only adaptation. Source switches/generation changes reset
    only affected filter banks. No unaligned source is pre-mixed/subtracted.
    """
    def __init__(self,refs):
        from aec_multiband_candidate import MultibandAlignment
        self.alignments={k:(MultibandAlignment(v) if k=="mac" or getattr(v,"alignment_method",None)=="multiband" else Alignment(v)) for k,v in refs.items()}
        self.banks={}
        from aec_reference_monitor_candidate import ReferenceProjectionMonitor
        self.reference_metrics=ReferenceProjectionMonitor()
    def reset_capture(self):
        self.reference_metrics.gap()
        for a in self.alignments.values():a.reset_capture()
        for e,_sig,_trained in self.banks.values():e.close()
        self.banks.clear()
    def process(self,raw):
        near=np.asarray(raw,dtype=np.int16)
        if len(near)!=FRAME:return near,{"mode":"passthrough","reason":"frame size"}
        far={};sources={}
        for k,a in self.alignments.items():
            f,inf=a.prepare(near);sources[k]=inf
            if f is not None:far[k]=f
        # One fixed active set per bank; independent channels passed interleaved.
        keys=tuple(far);modes={k:v["mode"] for k,v in sources.items()}
        unavailable=[k for k,m in modes.items() if m not in ("aligned","silent-reference","inactive")]
        info={"mode":"passthrough","referenceStage":"stream" if far or any(m=="silent-reference" for m in modes.values()) else "unavailable",
              "sources":sources,"referenceCoverage":"partial" if unavailable else "complete","unavailableSources":unavailable,
              "aligned":bool(far)}
        if not keys:
            self.reference_metrics.gap()
            if not unavailable:info["mode"]="silent-reference"
            elif any(m=="silent-reference" for m in modes.values()):info["mode"]="partial-silent-reference"
            return near,info
        nr=float(np.sqrt(np.mean(near.astype(float)**2)))
        # While a new joint filter learns, Rain's existing mono filter remains
        # available. One-source banks use exactly the preexisting native Echo.
        choices=[keys]
        if len(keys)>1 and "rain" in keys:choices.append(("rain",))
        for selected in choices:
            sig=tuple((sources[k]["referenceGeneration"],sources[k]["offset"],sources[k].get("leadSamples",960)) for k in selected)
            bank=self.banks.get(selected)
            if bank is None or bank[1]!=sig:
                if bank:bank[0].close()
                bank=(Echo() if len(selected)==1 else MultiEcho(len(selected)),sig,0)
            echo,_,trained=bank
            refs=far[selected[0]] if len(selected)==1 else np.column_stack([far[k] for k in selected])
            result=echo.process(near,refs)
            trained+=len(near);self.banks[selected]=(echo,sig,trained)
            rr=float(np.sqrt(np.mean(result.astype(float)**2)))
            fr=max(sources[k]["referenceRms"] for k in selected)
            info.update(referenceRms=round(fr,2),nearRms=round(nr,2),residualRms=round(rr,2),trainedMs=trained*1000//RATE,
                        correlation=max(sources[k]["correlation"] for k in selected))
            if trained<RATE or fr<8 or rr>nr*1.18+8:continue
            info["mode"]="cancelled";info["cancelledSources"]=list(selected)
            if set(selected)!=set(keys):info["referenceCoverage"]="partial"
            try:
                metrics=self.reference_metrics.offer(near,result,refs,(selected,sig))
                if metrics is not None:info["referenceCoherentMetrics"]=metrics
            except (ValueError,RuntimeError):pass
            return result,info
        self.reference_metrics.gap()
        info["cancelledSources"]=[]
        return near,info
    def close(self):
        self.reset_capture()
        self.reference_metrics.close()
        for a in self.alignments.values():a.close()

class TLSMacReference(MacReference):
    """One enrolled Mac, TLS 1.3, exact client certificate, private LAN bind.
    Start explicitly by constructing with the existing certificate directory.
    No disk audio, no public HTTP route, no additional service credentials.
    """
    def __init__(self,host,port,certdir):
        import socket,ssl,ipaddress
        addr=ipaddress.ip_address(host)
        if addr.version!=4 or not addr.is_private or addr.is_loopback or addr.is_unspecified:
            raise ValueError("private LAN IPv4 required")
        if not 1024<=port<=65535:raise ValueError("private listener port")
        ReferenceBuffer.__init__(self)
        self.stage="starting";self.failure=None;self.closed=False;self.proc=None;self.verified=False
        self.received_frames_total=0;self.nonzero_frames_total=0;self.last_nonzero=0.
        self.connection=None;self.listener=None
        certdir=Path(certdir)
        self.pin=ssl.PEM_cert_to_DER_cert((certdir/"client.crt").read_text())
        self.ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.minimum_version=self.ctx.maximum_version=ssl.TLSVersion.TLSv1_3
        self.ctx.verify_mode=ssl.CERT_REQUIRED
        self.ctx.load_verify_locations(cafile=str(certdir/"client.crt"))
        self.ctx.load_cert_chain(str(certdir/"server.crt"),str(certdir/"server.key"))
        self.host=host;self.port=port
        self.thread=threading.Thread(target=self._run,daemon=True,name="mac-playback-tls");self.thread.start()
    def _run(self):
        import socket,ssl
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
                self.listener=listener
                if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                listener.bind((self.host,self.port));listener.listen(1);listener.settimeout(1)
                self.stage="listening"
                while not self.closed:
                    try:raw,_peer=listener.accept()
                    except socket.timeout:continue
                    try:
                        with raw:
                            raw.settimeout(5)
                            with self.ctx.wrap_socket(raw,server_side=True) as tls:
                                self.connection=tls
                                if tls.getpeercert(binary_form=True)!=self.pin:raise PermissionError("unexpected enrolled peer")
                                tls.sendall(b"HBPCM1\r\n")
                                tls.settimeout(100)
                                with tls.makefile("rb",buffering=0) as f:
                                    self.stage="awaiting-consent"
                                    h=json.loads(f.readline(256))
                                    tls.settimeout(5)
                                    self._receive(tls,h)
                    except (ValueError,OSError,RuntimeError,ssl.SSLError) as e:
                        self.failure=type(e).__name__
                    finally:
                        self.connection=None;self.discontinuity();self.verified=False
                        self.stage="listening"
        except OSError as e:
            self.failure=type(e).__name__
        finally:
            self.listener=None;self.stage="closed" if self.closed else "unavailable"
    def _receive(self,tls,h):
        import socket
        if h.get("type")!="playback-pcm" or h.get("source")!="mac-system-output" or h.get("format")!="f32le" or h.get("channels")!=1:
            raise ValueError("unexpected playback header")
        rate=h.get("rate")
        if type(rate) is not int or not 8000<=rate<=192000 or rate*FRAME%RATE:
            raise ValueError("unsupported native sample rate")
        from aec_stream_resample_candidate import CausalPCM16
        count=rate*FRAME//RATE;resampler=CausalPCM16(rate);last_block=None
        self.discontinuity();self.verified=False;self.stage="stream";self.failure=None
        pending=bytearray()
        while not self.closed:
            try:
                b=tls.recv(4*count-len(pending))
            except socket.timeout:
                if self.stage!="stream-idle":
                    self.discontinuity();resampler=CausalPCM16(rate);last_block=None
                self.stage="stream-idle"
                continue
            if not b:break
            self.stage="stream"
            pending.extend(b)
            if len(pending)<4*count:continue
            b=bytes(pending);pending.clear()
            x=np.frombuffer(b,dtype="<f4")
            if not np.all(np.isfinite(x)):raise ValueError("nonfinite PCM")
            now=time.monotonic()
            if last_block is not None and now-last_block>.5:
                self.discontinuity();resampler=CausalPCM16(rate)
            last_block=now
            y=resampler.process(x)
            if len(y)!=FRAME:raise ValueError("resampling length")
            self.received_frames_total+=1
            if np.max(np.abs(y.astype(np.int32)))>12:
                self.verified=True;self.nonzero_frames_total+=1;self.last_nonzero=time.monotonic()
            self.append(y)
    def close(self):
        self.closed=True
        for x in (self.connection,self.listener):
            if x is not None:
                try:x.close()
                except OSError:pass

