"""Late-only timeline rejoin. Normal blocks retain all frames; a missed deadline
is explicitly counted, and a short fade-in resumes the shared timeline.
No retroactive output or replay. The caller must use separate state per lane.
"""
from array import array
import sys
RATE=48000
class DeadlineRejoin:
 def __init__(self,large_ms=50,lead_ms=20,fade_ms=10):
  self.large_ns=round(large_ms*1e6);self.lead_ns=round(lead_ms*1e6);self.fade_frames=round(fade_ms*RATE/1000);self.pending=False;self.events=0;self.skippedFrames=0;self.lastSkipNs=None;self.lastRejoinNs=None;self.lastRecoveryMs=None
 def choose(self,ideal,data,now,next_ns):
  n=len(data)//8;duration=round(n*1e9/RATE);delay=max(now-ideal,(next_ns or ideal)-ideal)
  if not self.pending and (delay>self.large_ns or (next_ns and next_ns<now and ideal-next_ns>self.large_ns)):
   self.pending=True;self.events+=1;self.lastSkipNs=now
  if not self.pending:return None,data,False
  # Cannot replace audio already committed to a native queue. Discard only a
  # block whose original deadline cannot be met, never future healthy blocks.
  boundary=max(now+self.lead_ns,next_ns or 0)
  if ideal<boundary:
   self.skippedFrames+=n;return None,None,True
  self.pending=False;self.lastRejoinNs=now;self.lastRecoveryMs=(now-self.lastSkipNs)/1e6
  x=array('f');x.frombytes(data)
  if sys.byteorder!='little':x.byteswap()
  for i in range(min(n,self.fade_frames)):
   gain=min(1.,(i+1)/self.fade_frames);x[2*i]*=gain;x[2*i+1]*=gain
  if sys.byteorder!='little':x.byteswap()
  return ideal,x.tobytes(),False
 def status(self):return dict(pending=self.pending,events=self.events,skippedFrames=self.skippedFrames,lastRecoveryMs=self.lastRecoveryMs,kind='late-only shared timeline rejoin; fade in')
