"""Authenticated owner data-plane epoch receipt; no credentials or PCM.
Only invoke ingest on authenticated local bridge control messages.
"""
import math,time,threading
class OwnerEpochReceipt:
    def __init__(self,wall=lambda:time.time()*1000,mono=lambda:time.monotonic()*1000):
        self.wall=wall;self.mono=mono;self.lock=threading.Lock();self.allowed={}
    def ingest(self,m):
        if m.get("type")!="owner-epoch-state" or m.get("clockBasis")!="owner-authority-wall-anchor" or type(m.get("allowed")) is not bool:return False
        k=(m.get("sourceId"),m.get("sourceEpoch"),m.get("rtcEpoch"))
        if not all(isinstance(v,str)and v for v in k):return False
        with self.lock:
            if not m["allowed"]:
                self.allowed.pop(k,None);return True
            expiry=m.get("validUntilUtcMs")
            if not isinstance(expiry,(int,float)) or not math.isfinite(expiry):return False
            remaining=expiry-self.wall()
            if not 0<remaining<=1500:return False
            for old in list(self.allowed):
                if old[0]==k[0] and old!=k:self.allowed.pop(old,None)
            self.allowed[k]=self.mono()+remaining;return True
    def deadline(self,s,e,r):
        with self.lock:return self.allowed.get((s,e,r),0)
    def valid(self,s,e,r,now=None):
        with self.lock:return self.allowed.get((s,e,r),0)>self.mono()
    def clear(self):
        with self.lock:self.allowed.clear()
