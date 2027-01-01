"""Timestamped raw RGB NUT pipe from the existing FFmpeg source; no new decoder.
Source PTS remains relative; observedAt remains decoded receiver arrival.
"""
import av,time,datetime as dt,uuid
class ForwardOnly:
 def __init__(self,f):self.f=f
 def read(self,n):return self.f.read(n)
 def readable(self):return True
 def seekable(self):return False
def timestamped_pipe_records(pipe,transport_epoch,stop,*,local_clock_witness=None):
 epoch=uuid.uuid4().hex;last=None
 with av.open(ForwardOnly(pipe),mode='r',format='nut') as c:
  stream=c.streams.video[0];stream.thread_count=1
  for frame in c.decode(stream):
   if stop.is_set():break
   witness=None
   if local_clock_witness is None:
    mono=time.monotonic_ns();utc=dt.datetime.now(dt.timezone.utc).isoformat()
   else:
    mono,legacy_utc_ns,witness=local_clock_witness.read_arrival()
    sec,ns=divmod(legacy_utc_ns,1_000_000_000)
    utc=(dt.datetime.fromtimestamp(sec,dt.timezone.utc)+dt.timedelta(microseconds=ns//1000)).isoformat()
   pts=frame.pts;tb=frame.time_base
   clock=None
   if pts is not None and tb is not None:
    t=float(pts*tb)
    if last is not None and t<last:epoch=uuid.uuid4().hex
    if last==t:continue
    last=t
    clock={'schema':1,'transportEpoch':transport_epoch,'decoderEpoch':epoch,'sourcePts':int(pts),'sourceTimebaseNumerator':tb.numerator,'sourceTimebaseDenominator':tb.denominator,'sourcePtsSeconds':t,'decodedArrivalMonotonicNs':mono,'decodedArrivalAt':utc,'captureTimeBasis':'source-pts-relative; exposure and common epoch unverified','estimatedCaptureAt':None,'captureUncertaintyMs':None}
    if witness is not None:clock['localClockWitness']=witness
   yield utc,mono,frame.to_ndarray(format='rgb24').tobytes(),clock
