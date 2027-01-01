"""Authenticated endpoint lifecycle for Housebot speaker linking.

This module does not start itself and makes no device changes when imported.
Only a mutually authenticated group server can request preparation or activation.
"""
import argparse,base64,hashlib,json,os,pathlib,select,signal,socket,ssl,struct,subprocess,sys,threading,time,uuid,queue,zlib
from speaker_catchup import AdaptiveCatchup,AdaptiveTimelineServo
from speaker_rejoin_candidate import DeadlineRejoin
MAX_LINE=262144
def local_now_ns():return time.perf_counter_ns() if sys.platform=="win32" else time.monotonic_ns()
def now_ms():return local_now_ns()/1_000_000
def read_exact(file,n):
    chunks=bytearray()
    while len(chunks)<n:
        part=file.read(n-len(chunks))
        if not part:raise EOFError("native audio helper closed")
        chunks.extend(part)
    return bytes(chunks)
def stop_process(p):
    if p is None:return
    if p.poll() is None:
        p.terminate()
        try:p.wait(timeout=2)
        except subprocess.TimeoutExpired:p.kill();p.wait(timeout=2)
    if p.stdin:p.stdin.close()
    if p.stdout:p.stdout.close()
    if p.stderr:p.stderr.close()
class MacSocketOrigin:
    """Launch GUI-bundled origin under the user's existing consent; closing owner socket ends mute."""
    def __init__(self,path,renderer_pid):
        app=pathlib.Path(path).parents[2]
        name=uuid.uuid4().hex
        root=pathlib.Path.home()/".housebot-linked-origin"
        root.mkdir(mode=0o700,exist_ok=True)
        self.path=root/(name+".sock");self.local=socket.socket(socket.AF_UNIX)
        self.stdin=None;self.stderr=None;self.stdout=None
        subprocess.run(["/usr/bin/open","-n","-a",str(app),"--args","--serve",str(renderer_pid),name],check=True,timeout=4)
        deadline=time.monotonic()+5
        try:
            while True:
                try:self.local.connect(str(self.path));break
                except (FileNotFoundError,ConnectionRefusedError):
                    if time.monotonic()>=deadline:raise TimeoutError("native origin socket did not appear")
                    time.sleep(.05)
            self.local.settimeout(4);self.stdout=self.local.makefile("rb",buffering=0)
        except Exception:self.local.close();raise
        self.closed=False
    def poll(self):return 0 if self.closed else None
    def terminate(self):
        self.closed=True
        try:self.local.shutdown(socket.SHUT_RDWR)
        except OSError:pass
        self.local.close()
    def wait(self,timeout=None):
        deadline=time.monotonic()+(timeout or 4)
        while self.path.exists():
            if time.monotonic()>deadline:raise subprocess.TimeoutExpired("native origin socket cleanup",timeout)
            time.sleep(.05)
        return 0
    def kill(self):self.terminate()
class Endpoint:
    def __init__(self,args,tls):
        self.args=args;self.tls=tls;self.lock=threading.Lock();self.revision=-1;self.renderer=None;self.origin=None;self.sender=None;self.epoch=0;self.rain_active=False;self.closed=False;self.physical=None;self.renderFramesAccepted=0;self.rendererReader=None;self.render_enabled=True;self.origin_enabled=False;self.reference_lease=None;self.output_uid=None;self.referenceReader=None;self.renderQueue=None;self.renderWriter=None;self.renderError=None;self.renderStats=None;self.clockStop=threading.Event();self.clockSocket=None;self.clockThread=None;self.routeMonitor=None;self.routeMonitorStop=threading.Event();self.networkOut=queue.Queue(maxsize=512);self.networkFault=None;self.networkStop=threading.Event()
    def send(self,obj,body=b""):
        if body:obj={**obj,"pcmBytes":len(body)}
        frame=(json.dumps(obj,separators=(",",":"))+"\n").encode()
        if len(frame)+len(body)>MAX_LINE:raise ValueError("oversize endpoint packet")
        with self.lock:
            while not self.networkStop.is_set():
                try:self.networkOut.put(frame+body,timeout=.1);return
                except queue.Full:
                    if self.networkFault:raise RuntimeError(self.networkFault)
            raise RuntimeError("media I/O owner stopped")
    def wait_line(self,pipe,limit=3):
        result=queue.Queue(maxsize=1)
        def reader():
            try:result.put(pipe.readline(4096))
            except Exception as e:result.put(e)
        t=threading.Thread(target=reader,daemon=True);t.start()
        try:line=result.get(timeout=limit)
        except queue.Empty:raise TimeoutError("native helper did not report ready")
        if isinstance(line,Exception):raise line
        if not line or len(line)>=4096:raise ValueError("invalid native helper receipt")
        return line.decode()
    def native_process(self,cmd,*,stdout=subprocess.DEVNULL,stdin=subprocess.PIPE):
        return subprocess.Popen(cmd,stdin=stdin,stdout=stdout,stderr=subprocess.PIPE,bufsize=0,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    def lease_write(self,state):
        root=pathlib.Path(self.args.reference_lease)
        root.mkdir(mode=0o700,exist_ok=True)
        temp=root/("reference-lease-request."+self.reference_lease+".tmp")
        temp.write_text(json.dumps({"leaseId":self.reference_lease,"state":state,"role":"group-render" if self.render_enabled else "origin-only","at":time.time_ns()//1000000}))
        os.chmod(temp,0o600);temp.replace(root/"reference-lease-request.json")
    def acquire_reference_lease(self):
        if not self.args.reference_lease:raise RuntimeError("exclusive source/reference lease is not configured")
        self.reference_lease=uuid.uuid4().hex
        self.lease_write("suspend")
        deadline=time.monotonic()+8
        try:
            while time.monotonic()<deadline:
                try:receipt=json.loads((pathlib.Path(self.args.reference_lease)/"reference-lease-receipt.json").read_text())
                except (OSError,ValueError):receipt={}
                if receipt.get("leaseId")==self.reference_lease and receipt.get("state")=="suspended":return
                time.sleep(.05)
            raise TimeoutError("prior physical reference did not acknowledge release")
        except Exception:
            self.lease_write("released");self.reference_lease=None;raise
    def rain_route(self,action):
        cmd=[sys.executable,self.args.rain_route,action,"--state",self.args.route_state]
        if action=="activate":cmd.extend(["--renderer-verified","--renderer-pid",str(self.renderer.pid)])
        return json.loads(subprocess.check_output(cmd,timeout=5,text=True))
    def probe_output(self,requested=None):
        if self.args.platform=="rain":
            info=self.rain_route("inspect")
            if info["origin_bus"]:raise RuntimeError("existing origin bus must be restored before activation")
            selected=requested or info["default"]
            if not any(x["id"]==selected for x in info["hardware"]):raise RuntimeError("requested physical sink unavailable")
            return selected
        cmd=[self.args.renderer,"discover"] if self.args.platform in ("windows-receive-only","windows-managed") else [self.args.discover] if self.args.discover else None
        if not cmd:raise RuntimeError("physical output discovery helper missing")
        outputs=json.loads(subprocess.check_output(cmd,text=True,timeout=5,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)))
        selected=next((d for d in outputs if d["uid"]==requested),None) if requested else next((d for d in outputs if d.get("defaultOutput")),None)
        if not selected or selected["channels"]<2:raise RuntimeError("requested stereo physical output unavailable")
        return selected["uid"]
    def prepare(self,revision,render_enabled=True,origin_enabled=False,output_uid=None):
        self.deactivate();self.revision=revision;self.render_enabled=render_enabled;self.origin_enabled=origin_enabled
        # No AudioClient, AVAudioEngine, or source tap is opened in this phase.
        if render_enabled:self.output_uid=self.probe_output(output_uid)
        elif not origin_enabled or self.args.platform!="mac":raise RuntimeError("unsupported origin-only role")
        if origin_enabled and self.args.platform=="mac" and not pathlib.Path(self.args.origin).is_file():raise RuntimeError("native origin unavailable")
        if origin_enabled and self.args.platform=="windows-managed" and (not self.args.origin or not self.args.kiosk_config or not pathlib.Path(self.args.origin).is_file() or not pathlib.Path(self.args.kiosk_config).is_file()):raise RuntimeError("managed kiosk origin enrollment missing")
        self.send({"type":"prepared","revision":revision,"deviceReady":True,"rendererReady":False,"originPrepared":origin_enabled,"outputUid":self.output_uid})
    def arm(self,revision):
        if revision!=self.revision or not self.render_enabled:raise RuntimeError("invalid renderer arm")
        if self.renderer is not None:return
        if self.probe_output(self.output_uid)!=self.output_uid:raise RuntimeError("physical output identity changed")
        ref_enabled=self.args.group_reference and self.args.platform in ("mac","mac-receive-only")
        if self.args.platform in ("mac","mac-receive-only","windows-receive-only","windows-managed"):
            cmd=[self.args.renderer,"render","--device-uid",self.output_uid] if self.args.platform in ("windows-receive-only","windows-managed") else [self.args.renderer,"--device-uid",self.output_uid]
            if ref_enabled:cmd.append("--reference")
        else:
            self.physical=self.output_uid
            cmd=[sys.executable,self.args.rain_pulse,"render","--device",self.physical]
        self.renderer=self.native_process(cmd,stdout=subprocess.PIPE if ref_enabled else subprocess.DEVNULL)
        receipt=self.wait_line(self.renderer.stderr)
        if "Housebot group renderer ready" not in receipt:raise RuntimeError("unexpected renderer receipt")
        self.send({"type":"armed","revision":revision,"rendererReady":True,"outputUid":self.output_uid})
        self.renderFramesAccepted=0;self.renderQueue=queue.Queue(maxsize=256);self.renderError=None;self.renderStats={"maxQueueDepth":0,"maxWriteMs":0.0,"minReceiveLeadMs":None,"minWriteLeadMs":None,"lateFramesDropped":0,"latePackets":0,"maxLateMs":0.0,"timelineShiftMs":0.0,"nativeTimelineShiftMs":0.0};self.nextAckNs=0;self.renderShiftNs=0;self.nextRenderNs=0;self.nativeShiftNs=0;self.nextNativeNs=0;self.catchup=AdaptiveTimelineServo();self.nativeCatchup=AdaptiveTimelineServo();self.renderRejoin=DeadlineRejoin();self.nativeRejoin=DeadlineRejoin();self.renderWriter=threading.Thread(target=self.write_render_queue,args=(self.renderer,self.renderQueue,revision),daemon=True);self.renderWriter.start()
        self.rendererReader=threading.Thread(target=self.read_renderer,args=(self.renderer,revision),daemon=True);self.rendererReader.start()
        if ref_enabled:
            self.referenceReader=threading.Thread(target=self.read_render_reference,args=(self.renderer,revision),daemon=True);self.referenceReader.start()
    def read_render_reference(self,process,revision):
        try:
            hdr=json.loads(self.wait_line(process.stdout))
            if hdr.get("type")!="group-render-reference" or hdr.get("channels")!=1 or hdr.get("rate")!=48000:raise ValueError("unknown physical reference format")
            while self.renderer is process:
                stamp,frames,flags=struct.unpack("<QII",read_exact(process.stdout,16))
                if frames<1 or frames>4096:raise ValueError("invalid physical render reference")
                pcm=read_exact(process.stdout,frames*4)
                if self.renderer is not process:return
                self.send({"type":"physical-reference","revision":revision,"localTimeMs":stamp/1e6,"rate":48000,"channels":1,"flags":flags,"pcm":base64.b64encode(pcm).decode()})
        except (OSError,EOFError,ValueError,TimeoutError):return
    def read_renderer(self,process,revision):
        try:
            while self.renderer is process:
                line=process.stderr.readline(4096)
                if not line:return
                text=line.decode(errors="replace").strip()
                print("renderer:",text,file=sys.stderr,flush=True)
                if text.startswith("native-timeline-shift ") and self.renderStats is not None:
                    for item in text.split()[1:]:
                        k,sep,v=item.partition("=")
                        if k=="signedShiftNs" and v.lstrip("-").isdecimal():self.renderStats["nativePhysicalShiftMs"]=int(v)/1e6
                if text.startswith("first-rendered "):
                    fields={}
                    for item in text.split()[1:]:
                        k,sep,v=item.partition("=")
                        if sep and v.isdecimal():fields[k]=int(v)
                    self.send({"type":"renderer-receipt","revision":revision,"basis":"local-native-host-time","receipt":fields})
        except (OSError,ValueError):return
    def activate(self,revision):
        if revision!=self.revision or self.render_enabled and (self.renderer is None or self.renderer.poll() is not None):raise RuntimeError("required endpoint role not prepared")
        if self.origin is not None:return
        if self.args.platform in ('mac-receive-only','windows-receive-only') or not self.origin_enabled:
            self.send({"type":"active","revision":revision,"activated":True});return
        if self.args.platform=="mac":
            self.acquire_reference_lease()
            self.origin=MacSocketOrigin(self.args.origin,self.renderer.pid if self.renderer else 0)
            cmd=None
        elif self.args.platform=="windows-managed":
            cmd=[sys.executable,self.args.origin,"--config",self.args.kiosk_config]
        else:
            if self.rain_route("inspect")["default"]!=self.physical:raise RuntimeError("Rain native default changed before origin route")
            self.rain_route("activate");self.rain_active=True
            route=self.rain_route("verify")
            if not route.get("physicalRendererVerified"):raise RuntimeError("physical renderer verification failed")
            self.routeMonitorStop.clear();self.routeMonitor=threading.Thread(target=self.watch_rain_route,daemon=True);self.routeMonitor.start()
            cmd=[sys.executable,self.args.rain_pulse,"origin","--device","housebot_origin.monitor"]
        if cmd:self.origin=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
        hdr=json.loads(self.wait_line(self.origin.stdout))
        if hdr.get("type")!="origin-stereo-pcm" or hdr.get("channels")!=2 or hdr.get("format")!="f32le" or not 8000<=hdr.get("rate",0)<=192000:raise RuntimeError("unexpected native origin format")
        self.epoch+=1
        self.send({"type":"active","revision":revision,"activated":True})
        if isinstance(self.origin,MacSocketOrigin):self.origin.local.settimeout(None)
        self.sender=threading.Thread(target=self.stream_origin,args=(self.origin,revision,self.epoch,hdr["rate"]),daemon=True);self.sender.start()
    def watch_rain_route(self):
        while not self.routeMonitorStop.wait(1):
            try:
                info=self.rain_route("verify")
                if not info.get("physicalRendererVerified"):raise RuntimeError("physical renderer not verified")
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:
                if self.routeMonitorStop.is_set():return
                print("Rain physical route lost:",str(e),file=sys.stderr,flush=True)
                self.networkFault="Rain physical route lost: "+str(e)
                return
    def stream_origin(self,process,revision,epoch,rate):
        sequence=0
        try:
            while self.origin is process:
                stamp,frames,reserved=struct.unpack("<QII",read_exact(process.stdout,16))
                if frames<1 or frames>4096 or reserved:raise ValueError("invalid native origin packet")
                pcm=read_exact(process.stdout,frames*8)
                if self.origin is not process:return
                msg={"type":"origin","revision":revision,"streamId":"native-local","epoch":epoch,"sequence":sequence,"localTimeMs":stamp/1e6,"rate":rate}
                if not any(pcm):self.send({**msg,"silenceFrames":frames})
                else:
                    compressor=zlib.compressobj(1,zlib.DEFLATED,-15);packed=compressor.compress(pcm)+compressor.flush();codec="deflate-f32le" if len(packed)<len(pcm) else "f32le";self.send({**msg,"pcmEncoding":codec,"pcmFrames":frames},packed if codec=="deflate-f32le" else pcm)
                sequence+=1
        except (OSError,EOFError,ValueError) as e:
            if self.origin is process:
                print("origin stream failed:",type(e).__name__,str(e),"native poll",process.poll(),file=sys.stderr,flush=True)
                if process.poll() is not None and getattr(process,"stderr",None):
                    try:print("origin native:",process.stderr.read(4096).decode(errors="replace"),file=sys.stderr,flush=True)
                    except OSError:pass
                self.networkFault="origin stream failed: "+str(e)
    def render(self,m):
        if not self.render_enabled or m["revision"]!=self.revision or self.renderer is None or self.renderer.poll() is not None:return
        if "pcmBinary" in m:
            n=m.get("pcmFrames");body=m["pcmBinary"]
            if type(n) is not int or not 1<=n<=4096:raise ValueError("invalid binary PCM frame count")
            if m.get("pcmEncoding")=="deflate-f32le":
                d=zlib.decompressobj(-15);data=d.decompress(body,n*8+1)
                if not d.eof or d.unused_data or d.unconsumed_tail:raise ValueError("invalid compressed PCM")
            elif m.get("pcmEncoding")=="f32le":data=body
            else:raise ValueError("invalid PCM encoding")
            if len(data)!=n*8:raise ValueError("invalid binary PCM length")
        elif "silenceFrames" in m:
            n=m["silenceFrames"]
            if type(n) is not int or not 1<=n<=4096 or "pcm" in m:raise ValueError("invalid silence packet")
            data=bytes(n*8)
        else:data=base64.b64decode(m["pcm"],validate=True)
        if len(data)%8 or len(data)<8 or len(data)>4096*8 or m["rate"]!=48000:raise ValueError("invalid render PCM")
        stamp=round(m.get("idealLocalTimeMs",m["localTimeMs"])*1e6)
        received=local_now_ns();lead=(stamp-received)/1e6
        if self.renderError:raise RuntimeError(self.renderError)
        if self.renderQueue is None:raise RuntimeError("renderer queue not armed")
        stats=self.renderStats
        rejoin_stamp,data,skipped=self.renderRejoin.choose(stamp,data,received,self.nextRenderNs)
        stats["renderRejoin"]=self.renderRejoin.status()
        stats["lateFramesDropped"]=self.renderRejoin.skippedFrames+self.nativeRejoin.skippedFrames
        if skipped:return
        if rejoin_stamp is not None:
            self.nextRenderNs=rejoin_stamp;self.catchup.speed=1.;self.catchup.fraction=0.
        stamp,data=self.servo_packet(stamp,data,received,stats,"render",self.catchup)
        # Backpressure preserves complete ordered packets; a true socket disconnect is reported separately.
        while self.renderer is not None:
            try:self.renderQueue.put((stamp,data,received,rejoin_stamp is not None),timeout=.1);break
            except queue.Full:continue
    def shift_packet(self,stamp,frames,now,stats,lane):
        shiftName="renderShiftNs" if lane=="render" else "nativeShiftNs";nextName="nextRenderNs" if lane=="render" else "nextNativeNs";metric="timelineShiftMs" if lane=="render" else "nativeTimelineShiftMs"
        shift=getattr(self,shiftName,0);nxt=getattr(self,nextName,0);target=stamp+shift
        lateness=now-target
        if lateness>0:
            # Rebuffer at the next future sample, retain all samples in order.
            stats["latePackets"]=stats.get("latePackets",0)+1;stats["maxLateMs"]=max(stats.get("maxLateMs",0),lateness/1e6)
            target=now+30_000_000
        target=max(target,nxt);shift=max(shift,target-stamp);setattr(self,shiftName,shift);setattr(self,nextName,target+round(frames*1e9/48000));stats[metric]=shift/1e6
        return target
    def servo_packet(self,ideal,data,now,stats,lane,servo):
        nextName="nextRenderNs" if lane=="render" else "nextNativeNs";metric="timelineShiftMs" if lane=="render" else "nativeTimelineShiftMs";servoKey="catchup" if lane=="render" else "nativeCatchup"
        target=getattr(self,nextName,0) or ideal
        if target<now:
            lateness=now-target;stats["latePackets"]=stats.get("latePackets",0)+1;stats["maxLateMs"]=max(stats.get("maxLateMs",0),lateness/1e6);target=now+30_000_000
        error=target-ideal;output=servo.process(data,error,target-now);setattr(self,nextName,target+round(len(output)//8*1e9/48000));stats[metric]=error/1e6;stats[servoKey]=servo.status();return target,output
    def report_render_stats(self,revision):
        now=local_now_ns()
        if now>=getattr(self,"nextAckNs",0):
            self.nextAckNs=now+1_000_000_000;self.send({"type":"render-ack","revision":revision,"framesAccepted":self.renderFramesAccepted,"deadlineTelemetry":dict(self.renderStats)})
    def write_render_queue(self,process,packets,revision):
        stats=self.renderStats
        try:
            while self.renderer is process:
                try:item=packets.get(timeout=.1)
                except queue.Empty:continue
                if item is None:return
                stamp,data,received,rejoined=item
                before=local_now_ns();receiveLead=(stamp-received)/1e6;writeLead=(stamp-before)/1e6
                stats["minReceiveLeadMs"]=receiveLead if stats["minReceiveLeadMs"] is None else min(stats["minReceiveLeadMs"],receiveLead)
                stats["minWriteLeadMs"]=writeLead if stats["minWriteLeadMs"] is None else min(stats["minWriteLeadMs"],writeLead)
                stats["maxQueueDepth"]=max(stats["maxQueueDepth"],packets.qsize())
                if rejoined and self.nextNativeNs<stamp:
                    self.nextNativeNs=stamp;self.nativeCatchup.speed=1.;self.nativeCatchup.fraction=0.
                native_stamp,data,skipped=self.nativeRejoin.choose(stamp,data,before,self.nextNativeNs)
                stats["nativeRejoin"]=self.nativeRejoin.status()
                stats["lateFramesDropped"]=self.renderRejoin.skippedFrames+self.nativeRejoin.skippedFrames
                if skipped:continue
                if native_stamp is not None:
                    self.nextNativeNs=native_stamp;self.nativeCatchup.speed=1.;self.nativeCatchup.fraction=0.
                stamp,data=self.servo_packet(stamp,data,before,stats,"native",self.nativeCatchup)
                block=struct.pack("<QII",stamp,len(data)//8,0)+data
                offset=0
                while offset<len(block):
                    written=process.stdin.write(block[offset:])
                    if not written:raise RuntimeError("native renderer pipe short write")
                    offset+=written
                process.stdin.flush();stats["maxWriteMs"]=max(stats["maxWriteMs"],(local_now_ns()-before)/1e6)
                self.renderFramesAccepted+=len(data)//8
                self.report_render_stats(revision)
        except (OSError,ValueError,RuntimeError) as e:
            if self.renderer is not process:return
            self.renderError=str(e)
            print("native render writer failed:",e,file=sys.stderr,flush=True)
            self.networkFault="native renderer writer failed: "+str(e)
    def deactivate(self):
        # Stop mute-while-tapped or source interception before shut down renderer.
        origin,self.origin=self.origin,None
        if origin:stop_process(origin)
        if self.sender:self.sender.join(timeout=2);self.sender=None
        if self.reference_lease:self.lease_write("released");self.reference_lease=None
        if self.rain_active:
            self.routeMonitorStop.set()
            if self.routeMonitor:self.routeMonitor.join(timeout=2);self.routeMonitor=None
            self.rain_route("restore");self.rain_active=False
        renderer,self.renderer=self.renderer,None
        if self.renderQueue:
            try:self.renderQueue.put_nowait(None)
            except queue.Full:pass
        if renderer:stop_process(renderer)
        if self.renderWriter:self.renderWriter.join(timeout=2);self.renderWriter=None
        self.renderQueue=None
        if self.rendererReader:self.rendererReader.join(timeout=2);self.rendererReader=None
        if self.referenceReader:self.referenceReader.join(timeout=2);self.referenceReader=None
        self.revision=-1
    def clock_lane(self):
        ctx=ssl.create_default_context(ssl.Purpose.SERVER_AUTH,cafile=self.args.server_cert);ctx.minimum_version=ctx.maximum_version=ssl.TLSVersion.TLSv1_3;ctx.load_cert_chain(self.args.client_cert,self.args.client_key);ctx.set_alpn_protocols(["housebot-clock/1"])
        while not self.clockStop.is_set():
            try:
                with socket.create_connection((self.args.host,self.args.port),timeout=5) as raw:
                    raw.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                    with ctx.wrap_socket(raw,server_hostname=self.args.host) as tls:
                        if hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest().upper()!=self.args.server_pin.replace(":","").upper() or tls.selected_alpn_protocol()!="housebot-clock/1":raise RuntimeError("clock lane identity mismatch")
                        self.clockSocket=tls;tls.settimeout(5)
                        with tls.makefile("rb") as f:
                            while not self.clockStop.is_set():
                                line=f.readline(4097);t1=now_ms()
                                if not line or len(line)>4096:break
                                m=json.loads(line)
                                if m.get("type")=="welcome":
                                    if m.get("deviceId")!=self.args.device_id or m.get("lane")!="clock":raise RuntimeError("clock lane welcome mismatch")
                                elif m.get("type")=="clock":tls.sendall((json.dumps({"type":"clock","t0":m["t0"],"t1":t1,"t2":now_ms()},separators=(",",":"))+"\n").encode())
                                else:raise ValueError("invalid clock lane command")
            except (OSError,ValueError,RuntimeError):pass
            finally:self.clockSocket=None
            self.clockStop.wait(.5)
    def dispatch(self,m,t1):
        typ=m.get("type")
        if typ=="welcome":
            if m["deviceId"]!=self.args.device_id:raise RuntimeError("assigned identity mismatch")
        elif typ=="keepalive":self.send({"type":"keepalive"})
        elif typ=="clock":self.send({"type":"clock","t0":m["t0"],"t1":t1,"t2":now_ms()})
        elif typ=="prepare":self.prepare(m["revision"],m.get("renderEnabled",True),m.get("originCapture",False),m.get("outputUid"))
        elif typ=="arm":self.arm(m["revision"])
        elif typ=="activate":self.activate(m["revision"])
        elif typ=="render":self.render(m)
        elif typ=="deactivate":self.deactivate()
        else:raise ValueError("unsupported server command")
    def loop(self):
        # OpenSSL session has exactly one I/O owner; native workers never read/write SSL directly.
        self.tls.setblocking(False);pending=bytearray();header=None;out=b"";offset=0;lastInbound=time.monotonic()
        self.clockThread=threading.Thread(target=self.clock_lane,daemon=True);self.clockThread.start()
        try:
            while True:
                if self.networkFault:raise RuntimeError(self.networkFault)
                if time.monotonic()-lastInbound>15:raise TimeoutError("media heartbeat timeout")
                if not out:
                    try:out=self.networkOut.get_nowait();offset=0
                    except queue.Empty:pass
                readable,writable,_=select.select([self.tls],[self.tls] if out else [],[],.005)
                if self.tls.pending() or readable:
                    try:data=self.tls.recv(65536)
                    except (ssl.SSLWantReadError,ssl.SSLWantWriteError,BlockingIOError):data=None
                    if data==b"":raise EOFError("media peer closed")
                    if data:
                        lastInbound=time.monotonic();pending.extend(data)
                        if len(pending)>MAX_LINE*2:raise ValueError("oversized media input backlog")
                        while True:
                            if header is None:
                                nl=pending.find(b"\n")
                                if nl<0:break
                                if nl>MAX_LINE:raise ValueError("oversized media header")
                                header=json.loads(bytes(pending[:nl]));del pending[:nl+1]
                                if "pcmBytes" in header:
                                    n=header["pcmBytes"]
                                    if type(n) is not int or not 1<=n<=4096*8 or "pcm" in header or "silenceFrames" in header:raise ValueError("invalid binary PCM header")
                            if "pcmBytes" in header:
                                n=header["pcmBytes"]
                                if len(pending)<n:break
                                header["pcmBinary"]=bytes(pending[:n]);del pending[:n]
                            m=header;header=None;self.dispatch(m,now_ms())
                if out and writable:
                    try:n=self.tls.send(out[offset:])
                    except (ssl.SSLWantReadError,ssl.SSLWantWriteError,BlockingIOError):n=0
                    offset+=n
                    if offset==len(out):out=b"";offset=0
        finally:
            self.networkStop.set()
            try:self.deactivate()
            finally:
                self.clockStop.set()
                if self.clockSocket:
                    try:self.clockSocket.shutdown(socket.SHUT_RDWR)
                    except OSError:pass
                if self.clockThread:self.clockThread.join(timeout=2)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--device-id",required=True);p.add_argument("--host",required=True);p.add_argument("--port",type=int,required=True)
    p.add_argument("--server-cert",required=True);p.add_argument("--client-cert",required=True);p.add_argument("--client-key",required=True);p.add_argument("--server-pin",required=True)
    p.add_argument("--platform",choices=["mac","mac-receive-only","windows-receive-only","windows-managed","rain"],required=True);p.add_argument("--renderer");p.add_argument("--origin");p.add_argument("--kiosk-config");p.add_argument("--discover");p.add_argument("--reference-lease");p.add_argument("--group-reference",action="store_true");p.add_argument("--reconnect",action="store_true");p.add_argument("--rain-route");p.add_argument("--rain-pulse");p.add_argument("--route-state",default=str(pathlib.Path.home()/".housebot-group-routing.json"))
    a=p.parse_args()
    if a.platform=="mac" and (not a.renderer or not a.origin):p.error("native renderer and origin required")
    if a.platform in ('mac-receive-only','windows-receive-only','windows-managed') and not a.renderer:p.error('native renderer required')
    if a.platform=='windows-managed' and (not a.origin or not a.kiosk_config):p.error('managed kiosk source helper/config required')
    if a.platform=="rain" and (not a.rain_route or not a.rain_pulse):p.error("native Rain adapters required")
    ctx=ssl.create_default_context(ssl.Purpose.SERVER_AUTH,cafile=a.server_cert);ctx.minimum_version=ctx.maximum_version=ssl.TLSVersion.TLSv1_3;ctx.load_cert_chain(a.client_cert,a.client_key)
    stopping=threading.Event();current=[None]
    def stopped(signum,frame):
        stopping.set()
        if current[0]:
            try:current[0].shutdown(socket.SHUT_RDWR)
            except OSError:pass
    signal.signal(signal.SIGTERM,stopped);signal.signal(signal.SIGINT,stopped)
    delay=1
    while not stopping.is_set():
        started=time.monotonic()
        try:
            with socket.create_connection((a.host,a.port),timeout=5) as raw:
                raw.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                with ctx.wrap_socket(raw,server_hostname=a.host) as tls:
                    current[0]=tls
                    if hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest().upper()!=a.server_pin.replace(":","").upper():raise RuntimeError("server pin changed")
                    tls.settimeout(15)
                    Endpoint(a,tls).loop()
        except (OSError,EOFError,ValueError,RuntimeError,subprocess.SubprocessError,TimeoutError) as error:
            if not a.reconnect or stopping.is_set():raise
            print(f"speaker endpoint disconnected: {type(error).__name__}: {error}",file=sys.stderr,flush=True)
            import traceback; traceback.print_exc()
        finally:current[0]=None
        if not a.reconnect or stopping.is_set():break
        if time.monotonic()-started>30:delay=1
        stopping.wait(delay);delay=min(5,delay*2)
if __name__=="__main__":main()
