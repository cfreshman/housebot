"""Bounded per-source cache bridges 2Hz immutable snapshots with slower exact authority receipts."""
import datetime as dt
import hashlib
import json
from collections import OrderedDict
from pathlib import Path

def timestamp(value):
    try:return dt.datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()
    except (TypeError,ValueError,AttributeError):return None

class FrameWitnessCache:
    def __init__(self,source,limit=4,max_age=1.8,fallback_age=.8):
        self.source=source;self.limit=limit;self.max_age=max_age;self.fallback_age=fallback_age
        self.frames=OrderedDict();self.last_time=-float("inf")
        self.jpg_reads=0;self.duplicate_meta=0
    def prune(self,now):
        for sha,(_,_,t) in list(self.frames.items()):
            if t<=self.last_time or now-t>self.max_age:self.frames.pop(sha)
    def capture(self,metapath,jpgpath,now):
        self.prune(now);m=json.loads(Path(metapath).read_text())
        t=timestamp(m.get("observedAt"));sha=m.get("sha256")
        if m.get("source")!=self.source or not isinstance(sha,str) or t is None or t<=self.last_time or not -.25<=now-t<=self.max_age:return
        if sha in self.frames:self.duplicate_meta+=1;return
        self.jpg_reads+=1;raw=Path(jpgpath).read_bytes()
        # Preserve original double-read/hash guard against independent atomic replacements.
        if json.loads(Path(metapath).read_text())!=m or hashlib.sha256(raw).hexdigest()!=sha:return
        self.frames[sha]=(m,raw,t)
        while len(self.frames)>self.limit:self.frames.popitem(last=False)
    def choose(self,authority,now):
        self.prune(now);w=authority.get("sources",{}).get(self.source,{})
        exact=(authority.get("authority")=="independent-camera-registration" and w.get("validCameraGeometry") is True and w.get("state")=="registered")
        if exact:
            item=self.frames.get(w.get("frameSha256"))
            if item is not None and item[0].get("observedAt")==w.get("observedAt") and -.25<=now-item[2]<=self.max_age:return item[0],item[1],w
        # Same preexisting policy: only after .8s without exact witness provide 2-D frame.
        ready=[x for x in self.frames.values() if self.fallback_age<=now-x[2]<=self.max_age]
        if ready:
            m,raw,_=max(ready,key=lambda x:x[2]);return m,raw,{}
        return None
    def commit(self,m,now):
        t=timestamp(m.get("observedAt"))
        if t is None or t<=self.last_time:raise ValueError("non-monotonic frame commit")
        self.last_time=t;self.prune(now)

