"""Timestamp anchors for actual physical render PCM blocks. Separate from PCM.
Reference time may be hub monotonic or WASAPI QPC; never silently wall-map it.
"""
from dataclasses import dataclass
import math,time

def sample_ns(n,rate):return round(n*1_000_000_000/rate)
class ReferenceBlockClock:
 def __init__(self,rate,native_block,causal_delay_ns,*,tolerance_ns=5_000_000):
  if rate<=0 or native_block<=0:raise ValueError('invalid timing block')
  self.rate=rate;self.block=native_block;self.delay=causal_delay_ns;self.tolerance=tolerance_ns;self.reset()
 def reset(self):self.pending=0;self.start=None;self.expected=None
 def push(self,packet_start_ns,frames,*,discontinuity=False,valid=True):
  if discontinuity:self.reset()
  if frames<=0:raise ValueError('empty clock packet')
  valid=valid and isinstance(packet_start_ns,int) and packet_start_ns>=0
  if valid and self.expected is not None and abs(packet_start_ns-self.expected)>self.tolerance:self.start=None
  if not valid:self.start=None
  if self.pending==0:self.start=packet_start_ns if valid else None
  self.pending+=frames;out=[]
  while self.pending>=self.block:
   end=None if self.start is None else self.start+sample_ns(self.block,self.rate)-self.delay
   out.append(end);self.pending-=self.block
   if self.start is not None:self.start+=sample_ns(self.block,self.rate)
   elif valid and self.pending<=frames:self.start=packet_start_ns+sample_ns(frames-self.pending,self.rate)
  self.expected=packet_start_ns+sample_ns(frames,self.rate) if valid else None
  return out
@dataclass(frozen=True)
class ClockWallAnchor:
 basis:str;clockNs:int;wallNs:int;uncertaintyMs:float;epoch:str
 def to_utc_ms(self,clock_ns,epoch):
  if epoch!=self.epoch or not isinstance(clock_ns,int)or not math.isfinite(self.uncertaintyMs):return None
  return (self.wallNs+clock_ns-self.clockNs)/1e6

def local_qpc_wall_anchor():
 # Windows perf_counter_ns and native WASAPI QPC100ns refer to QPC; never use monotonic_ns.
 pairs=[]
 for _ in range(12):
  a=time.perf_counter_ns();w=time.time_ns();b=time.perf_counter_ns();pairs.append((b-a,(a+b)//2,w))
 span,q,w=min(pairs);return ClockWallAnchor('windows-qpc',q,w,span/2e6,'same-box-qpc')
if __name__=='__main__':
 s=ReferenceBlockClock(48000,3840,625000);a=1_000_000_000;n=0;out=[]
 for k in (1024,1024,1024,1024,704):out+=s.push(a+sample_ns(n,48000),k);n+=k
 assert out==[a+80_000_000-625_000] and s.pending==960
 q=s.push(a+sample_ns(n,48000),2880);assert q==[a+160_000_000-625_000]
 assert s.push(a+300_000_000,3840,discontinuity=True)==[a+380_000_000-625_000]
 assert s.push(0,3840,valid=False)==[None]
 print('exact clock anchor arithmetic / invalid time / discontinuity passed')
