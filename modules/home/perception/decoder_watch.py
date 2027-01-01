"""Timing-only per-decoder recovery guard; no camera commands or media retention."""
import time, threading
class DecoderWatch:
 def __init__(self,proc,probe,stop,grace=5.0):
  self.proc=proc;self.probe=probe;self.stop=stop;self.grace=grace;self.finished=threading.Event();self.reason=None
  self.last_frame=time.monotonic();self.flow_started=None;self.baseline=probe.decoder_status();self.thread=threading.Thread(target=self.run,daemon=True)
 def start(self):self.thread.start()
 def frame(self):self.last_frame=time.monotonic()
 def close(self):self.finished.set();self.thread.join(timeout=1)
 def run(self):
  while not self.finished.wait(.20) and not self.stop.is_set() and self.proc.poll() is None:
   now=time.monotonic();s=self.probe.decoder_status()
   if s['clockEpoch']!=self.baseline['clockEpoch']:self.reason='source-pts-discontinuity'
   else:
    if s['packetAge']<.5 and s['videoPtsCount']>self.baseline['videoPtsCount']:
     if self.flow_started is None:self.flow_started=now
    else:self.flow_started=None
    if self.flow_started is not None and now-max(self.last_frame,self.flow_started)>self.grace and s['videoPtsCount']-self.baseline['videoPtsCount']>=10:self.reason='packet-flow-no-decoded-frames'
   if self.reason:
    # Stop exact current child only. Existing camera and fanout remain running.
    try:self.proc.terminate()
    except OSError:pass
    return
