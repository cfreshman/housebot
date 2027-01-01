"""Bounded per-destination timing recovery. No block discarded or replayed.
Fixed-rate output can shorten lag only by time compression; process every input
block and explicitly report changed output sample count, not dropped frames.
"""
from array import array
import math,sys
RATE=48000
class AdaptiveCatchup:
 def __init__(self,max_speed=1.02,target_ms=25,min_lead_ms=80):
  if not 1<=max_speed<=1.03:raise ValueError('invalid recovery speed')
  self.max_speed=max_speed;self.target_ms=target_ms;self.min_lead_ms=min_lead_ms;self.fraction=0.;self.inputFrames=0;self.outputFrames=0;self.recoveredNs=0;self.speed=1.
 def process(self,pcm,offset_ns,lead_ns):
  if len(pcm)%8 or not pcm:raise ValueError('expected stereo float32 PCM')
  n=len(pcm)//8;excess=max(0,offset_ns-round(self.target_ms*1e6));lead=lead_ns/1e6
  target=1. if excess==0 or lead<self.min_lead_ms else min(self.max_speed,1+excess/5e9)
  self.speed+=(target-self.speed)*.15
  if target==1 and self.speed-1<1e-4:self.speed=1.
  desired=n/self.speed+self.fraction;count=max(1,min(n,round(desired)));self.fraction=desired-count
  max_reduction=min(n-1,math.floor(excess*RATE/1e9))
  if lead<self.min_lead_ms:max_reduction=0
  count=max(n-max_reduction,count)
  if count==n:result=pcm
  else:
   x=array('f');x.frombytes(pcm)
   if sys.byteorder!='little':x.byteswap()
   y=array('f');scale=(n-1)/max(1,count-1)
   for k in range(count):
    t=k*scale;i=min(n-1,int(t));j=min(n-1,i+1);f=t-i
    y.append(x[2*i]*(1-f)+x[2*j]*f);y.append(x[2*i+1]*(1-f)+x[2*j+1]*f)
   if sys.byteorder!='little':y.byteswap()
   result=y.tobytes()
  recovered=round((n-count)*1e9/RATE);self.inputFrames+=n;self.outputFrames+=count;self.recoveredNs+=recovered
  return result,recovered
 def status(self):
  return dict(inputFrames=self.inputFrames,outputFrames=self.outputFrames,compressedFrames=self.inputFrames-self.outputFrames,recoveredMs=self.recoveredNs/1e6,speed=self.speed,kind='bounded-rate-resample; no input packet discarded')

class AdaptiveTimelineServo:
 """Signed, continuous timing servo for ideal shared-clock timestamp changes.
 Positive error means delayed: compress slowly. Negative error means early:
 expand slowly. No packet skipped; output sample count changes explicitly.
 """
 def __init__(self,max_rate_delta=.02,target_ms=1.0,min_advance_lead_ms=80):
  self.limit=max_rate_delta;self.deadband=target_ms*1e6;self.min_advance_lead_ns=min_advance_lead_ms*1e6;self.speed=1.;self.fraction=0.;self.inputFrames=0;self.outputFrames=0;self.compressedFrames=0;self.expandedFrames=0;self.lastErrorMs=0.;self.maxErrorMs=0.
 def process(self,pcm,error_ns,lead_ns):
  if len(pcm)%8 or not pcm:raise ValueError('expected f32 stereo')
  n=len(pcm)//8;self.lastErrorMs=error_ns/1e6;self.maxErrorMs=max(self.maxErrorMs,abs(self.lastErrorMs))
  effective=math.copysign(max(0,abs(error_ns)-self.deadband),error_ns)
  delta=max(-self.limit,min(self.limit,effective/5e8))
  if delta>0 and lead_ns<self.min_advance_lead_ns:delta=0
  target=1+delta;self.speed+=(target-self.speed)*.15
  if abs(self.speed-1)<1e-5:self.speed=1.
  desired=n/self.speed+self.fraction;count=max(1,round(desired));self.fraction=desired-count
  # Never intentionally pass the ideal target; bounded correction not a discontinuity.
  max_adjust=math.floor(abs(effective)*RATE/1e9)
  if effective>0:count=max(n-min(n-1,max_adjust),min(n,count))
  elif effective<0:count=min(n+max_adjust,max(n,count))
  else:count=n
  if lead_ns<self.min_advance_lead_ns and count<n:count=n
  if count==n:result=pcm
  else:
   x=array('f');x.frombytes(pcm)
   if sys.byteorder!='little':x.byteswap()
   y=array('f');scale=(n-1)/max(1,count-1)
   for k in range(count):
    t=k*scale;i=min(n-1,int(t));j=min(n-1,i+1);f=t-i
    y.append(x[2*i]*(1-f)+x[2*j]*f);y.append(x[2*i+1]*(1-f)+x[2*j+1]*f)
   if sys.byteorder!='little':y.byteswap()
   result=y.tobytes()
  self.inputFrames+=n;self.outputFrames+=count;self.compressedFrames+=max(0,n-count);self.expandedFrames+=max(0,count-n)
  return result
 def status(self):return dict(inputFrames=self.inputFrames,outputFrames=self.outputFrames,compressedFrames=self.compressedFrames,expandedFrames=self.expandedFrames,speed=self.speed,lastErrorMs=self.lastErrorMs,maxErrorMs=self.maxErrorMs,kind='signed bounded rate slew; every input packet processed')
