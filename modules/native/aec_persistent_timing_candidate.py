"""Persistent device->mic delay in a verified timestamp basis, not buffer offsets.
Numerical state only; no PCM retention, no playback. Seed offset across transport
reconnect only if physical identity, path epoch and clock mapping are valid.
"""
from dataclasses import dataclass,asdict
from collections import deque
from statistics import median
import math,json,time,os
from pathlib import Path
RATE=16000
@dataclass(frozen=True)
class ReferenceAnchor:
 sourceId:str;endpointUid:str;clockBasis:str;generation:int;endIndex:int;endUtcMs:float;uncertaintyMs:float
@dataclass(frozen=True)
class DelayPrior:
 sourceId:str;endpointUid:str;micId:str;clockBasis:str;pathEpoch:str;delayMs:float;uncertaintyMs:float;verifiedMatches:int;observedUtcMs:float

def delay_from_verified_alignment(anchor,near_count,near_end_utc_ms,offset):
 """actual effective reference-sample timestamp -> microphone sample time"""
 return near_end_utc_ms+(anchor.endIndex-offset-near_count)*1000/RATE-anchor.endUtcMs

def offset_from_delay(anchor,near_count,near_end_utc_ms,prior,*,mic_id,path_epoch,max_clock_uncertainty_ms=5):
 if (anchor.sourceId,anchor.endpointUid,anchor.clockBasis,mic_id,path_epoch)!=(prior.sourceId,prior.endpointUid,prior.clockBasis,prior.micId,prior.pathEpoch):return None
 if prior.verifiedMatches<3 or not math.isfinite(anchor.uncertaintyMs)or not math.isfinite(prior.uncertaintyMs)or anchor.uncertaintyMs+prior.uncertaintyMs>max_clock_uncertainty_ms:return None
 if not math.isfinite(anchor.endUtcMs)or abs(near_end_utc_ms-anchor.endUtcMs)>1500:return None
 return round(anchor.endIndex-near_count-(anchor.endUtcMs+prior.delayMs-near_end_utc_ms)*RATE/1000)

class DelayLearner:
 def __init__(self,sourceId,endpointUid,micId,clockBasis,pathEpoch):self.keys=(sourceId,endpointUid,micId,clockBasis,pathEpoch);self.recent=deque(maxlen=8);self.prior=None
 def observe(self,anchor,near_count,near_end_utc_ms,offset,correlation,unique_margin):
  if (anchor.sourceId,anchor.endpointUid,self.keys[2],anchor.clockBasis,self.keys[4])!=self.keys or anchor.uncertaintyMs>3 or correlation<.40 or unique_margin<.03:return None
  d=delay_from_verified_alignment(anchor,near_count,near_end_utc_ms,offset)
  if not math.isfinite(d)or not -50<=d<=1200:return None
  if self.prior and abs(d-self.prior.delayMs)>max(10,3*self.prior.uncertaintyMs):self.prior=None;self.recent.clear() # real path timing change must relearn, not overwrite single guess
  self.recent.append((d,anchor.uncertaintyMs))
  if len(self.recent)<3:return None
  med=median(v for v,u in self.recent);spread=max(abs(v-med)for v,u in self.recent);unc=spread+max(u for v,u in self.recent)
  if spread>2 or unc>5:return None
  self.prior=DelayPrior(*self.keys,med,unc,len(self.recent),time.time()*1000);return self.prior
 def save(self,path):
  if not self.prior:return False
  p=Path(path);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(asdict(self.prior),allow_nan=False),encoding='utf-8');os.replace(tmp,p);return True

if __name__=='__main__':
 learner=DelayLearner('fixture','uid','mic','hub-sample-clock','path1');a=ReferenceAnchor('fixture','uid','hub-sample-clock',1,16000,1000,0.5)
 # reference end at1s; corresponding mic sample end at1.037s.
 for i in range(3):p=learner.observe(a,16000,1037,0,.8,.15)
 assert p and abs(p.delayMs-37)<1e-6
 # transport reconnect resets buffer index, physical delay is unchanged.
 b=ReferenceAnchor('fixture','uid','hub-sample-clock',21,1600,2000,.5);o=offset_from_delay(b,near_count=35200,near_end_utc_ms=2037,prior=p,mic_id='mic',path_epoch='path1');assert o==-33600,o
 assert offset_from_delay(b,35200,2037,p,mic_id='mic',path_epoch='moved') is None
 assert learner.observe(a,16000,1060,0,.8,.15) is None and learner.prior is None
 print('verified physical delay survives transport index reset; path-change invalidates, no cold signal required')
