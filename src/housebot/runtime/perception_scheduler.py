"""Small cooperative perception admission primitives, no global process control."""
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from contextlib import contextmanager
import os, pathlib

PRIORITY={"realtime":0,"interactive":1,"background":2}
@dataclass(frozen=True)
class Request:
    key: str
    lane: str
    value: object
    captured_at: float
    max_age_s: float
    resource: str|None=None

class LatestQueue:
    """One pending request per configured stream; newer samples supersede pending only."""
    def __init__(self, keys, clock=monotonic):
        self.keys=frozenset(keys); self.clock=clock; self._lock=Lock();self._pending={}
        self.counts=dict(submitted=0,superseded=0,expired=0,admitted=0,deferred=0)
    def offer(self, request):
        if request.key not in self.keys or request.lane not in PRIORITY or request.max_age_s<=0:
            raise ValueError("Unknown stream/lane or age spec")
        with self._lock:
            self.counts["submitted"]+=1
            old=self._pending.get(request.key)
            if old:
                self.counts["superseded"]+=1
                if old.captured_at>request.captured_at:return
            self._pending[request.key]=request
    def take(self, allow=lambda r:True):
        with self._lock:
            now=self.clock()
            for k,r in list(self._pending.items()):
                if now-r.captured_at>r.max_age_s:self.counts["expired"]+=1;del self._pending[k]
            for k,r in sorted(self._pending.items(),key=lambda kv:(PRIORITY[kv[1].lane],kv[1].captured_at)):
                if not allow(r):
                    self.counts["deferred"]+=1;continue
                del self._pending[k];self.counts["admitted"]+=1;return r
    def status(self):
        with self._lock:return dict(self.counts,pending=len(self._pending),oldestPendingMs=round(max((max(0,self.clock()-r.captured_at)*1000 for r in self._pending.values()),default=0)))

def capacity_decision(health,*,ram_mib=0,gpu_mib=0,realtime_healthy=True):
    """Advisory, no fixed hardware assumptions; requested headroom from measured worker profile."""
    if not realtime_healthy:return "defer_realtime_backpressure"
    ram=health.get("ram",{}).get("availableMiB")
    gpu=health.get("gpu",{}).get("freeMiB")
    if ram_mib and ram is not None and ram<ram_mib:return "defer_ram"
    if gpu_mib and gpu is not None and gpu<gpu_mib:return "defer_vram"
    if (ram_mib and ram is None) or (gpu_mib and gpu is None):return "unmeasured"
    return "ready"

@contextmanager
def exclusive_resource(path):
    """Cooperating bounded-heavy jobs share an OS lock. No kill, no stale PID files."""
    path=pathlib.Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("a+b") as f:
        f.seek(0,os.SEEK_END)
        if f.tell()==0:f.write(b"\0");f.flush()
        f.seek(0)
        held=False
        try:
            if os.name=="nt":
                import msvcrt
                try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);held=True
                except OSError:pass
            else:
                import fcntl
                try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);held=True
                except BlockingIOError:pass
            yield held
        finally:
            if held:
                f.seek(0)
                if os.name=="nt":msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
                else:fcntl.flock(f,fcntl.LOCK_UN)
