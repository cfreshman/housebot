"""Owner-local Windows named-pipe consumer for the accepted-call PCM lane."""
import base64,io,json,threading,time
from intercom_host_pcm_lane_integrated_candidate import Admission
class HostIntercomPipe:
    def __init__(self,endpoint,token,on_reference=lambda a,m:None):
        if not endpoint.startswith(r"\\.\pipe\housebot-intercom-") or len(token)<32:raise ValueError("private local pipe required")
        self.endpoint=endpoint;self.token=token;self.on_reference=on_reference;self.lock=threading.Lock();self.pipe=None;self.admission=None;self.stop=threading.Event()
        self.reader=threading.Thread(target=self._read,daemon=True,name="intercom-local-control");self.reader.start()
    def _read(self):
        while not self.stop.is_set():
            try:
                with open(self.endpoint,"r+b",buffering=0) as p:
                    with self.lock:self.admission=None;p.write((json.dumps({"type":"hello","role":"control","token":self.token})+"\n").encode())
                    reader=io.BufferedReader(p,buffer_size=65536)
                    while not self.stop.is_set():
                        line=reader.readline(16384)
                        if not line:break
                        if not line.endswith(b"\n"):raise ValueError("incomplete local control frame")
                        m=json.loads(line)
                        if m.get("type")=="reference":
                            if self.admission:self.on_reference(self.admission,m)
                            continue
                        if m.get("type")!="admission":continue
                        a=m.get("admission")
                        with self.lock:
                            self.admission=(Admission(a["sessionId"],a["epoch"],a["micId"],a["micGeneration"],a["policy"],a["denoise"]) if a else None)
            except (OSError,ValueError,KeyError,TypeError):pass
            finally:
                with self.lock:self.admission=None
            self.stop.wait(.25)
    def current(self):
        # Never block the capture thread behind a local IPC write.
        return self.admission
    def publish(self,a,pcm,meta):
        with self.lock:
            if self.admission!=a or self.stop.is_set():return
            if not self.pipe:
                try:
                    self.pipe=open(self.endpoint,"wb",buffering=0)
                    self.pipe.write((json.dumps({"type":"hello","role":"pcm","token":self.token})+"\n").encode())
                except OSError:self.pipe=None;return
            m={"type":"pcm","admission":{"sessionId":a.session_id,"epoch":a.epoch,"micId":a.mic_id,"micGeneration":a.mic_generation,"policy":a.mode,"denoise":a.denoise},"meta":meta,"pcm":base64.b64encode(pcm).decode()}
            try:self.pipe.write((json.dumps(m,separators=(",",":"))+"\n").encode())
            except OSError:
                try:self.pipe.close()
                except OSError:pass
                self.pipe=None
    def close(self):
        self.stop.set();self.admission=None
        # Reader may be blocked in OS I/O; owner-side close unblocks it.
