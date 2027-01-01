"""Owner-local, playback-ready duck marker. No audio or volume operations."""
import json,os,tempfile,threading,time
from pathlib import Path
MARKER=Path.home()/".housebot-intercom-playback-duck.json"
def write_marker(path,value):
    fd,tmp=tempfile.mkstemp(prefix=path.name+".",dir=str(path.parent))
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,"w") as f:json.dump(value,f);f.flush()
        os.replace(tmp,path)
    finally:
        try:os.unlink(tmp)
        except FileNotFoundError:pass
class PlaybackReadyLease:
    def __init__(self,path=MARKER,clock=time.monotonic_ns,write=write_marker,ttl_ns=2_800_000_000,heartbeat=.5):
        self.path=path;self.clock=clock;self.write=write;self.ttl_ns=ttl_ns;self.heartbeat=heartbeat;self.stop=threading.Event();self.thread=None;self.started=False
    def publish(self,active):
        now=self.clock();self.write(self.path,{"schema":1,"active":active,"expiresMonotonicNs":now+self.ttl_ns if active else now})
    def start(self):
        if self.started:return
        self.publish(True);self.started=True
        def renew():
            while not self.stop.wait(self.heartbeat):
                try:self.publish(True)
                except OSError:break
        self.thread=threading.Thread(target=renew,daemon=True);self.thread.start()
    def finish(self,delivered):
        if not self.started:return
        self.stop.set()
        if self.thread:self.thread.join(timeout=1)
        # Success tail bridges the host's fired receipt to the pending-response
        # lease. Failure releases immediately. Crash expires on monotonic TTL.
        self.publish(bool(delivered))

