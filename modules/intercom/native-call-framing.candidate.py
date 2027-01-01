"""Native Intercom call-only framing, gain, and reference mapping (no audio by import)."""
import math,struct,time
from dataclasses import dataclass
from array import array
from sys import byteorder
RATE=48000
FRAME_NS=1e9/RATE
IN_HEADER=struct.Struct("<QII")
REF_HEADER=struct.Struct("<QQII")
def stereo_frame(mono,gain=1.0):
 if not 0<=gain<=1 or not math.isfinite(gain):raise ValueError("invalid existing call gain")
 if not 1<=len(mono)<=4096:raise ValueError("invalid PCM block")
 out=array('f')
 for value in mono:
  if not math.isfinite(value):raise ValueError("nonfinite PCM")
  y=max(-1.,min(1.,float(value)*gain));out.extend((y,y))
 if byteorder!='little':out.byteswap()
 return out.tobytes()
class CallScheduler:
 def __init__(self,clock=time.perf_counter_ns,lead_ms=40):
  self.clock=clock;self.lead_ns=int(lead_ms*1e6);self.next_ns=None;self.total=0;self.rebases=0
 def packet(self,mono,gain=1.):
  now=self.clock();minimum=now+self.lead_ns
  if self.next_ns is None:self.next_ns=minimum
  elif self.next_ns<minimum-20_000_000:self.next_ns=minimum;self.rebases+=1
  t=self.next_ns;n=len(mono);self.next_ns=t+round(n*FRAME_NS);self.total+=n
  return IN_HEADER.pack(t,n,0)+stereo_frame(mono,gain)
@dataclass(frozen=True)
class ClockMap:
 offset_ns:int
 uncertainty_ms:float
 def to_utc_ms(self,qpc_ns):return (qpc_ns+self.offset_ns)/1e6
def qpc_wall_map(clock=time.perf_counter_ns,wall=time.time_ns,rounds=12):
 best=None
 for _ in range(rounds):
  a=clock();w=wall();b=clock()
  if b<a:continue
  span=b-a;candidate=(span,w-(a+b)//2)
  if best is None or span<best[0]:best=candidate
 if best is None:raise RuntimeError("QPC wall bracket unavailable")
 # This is a digital clock estimate, not acoustic or hardware-volume proof.
 return ClockMap(best[1],best[0]/2e6+1.0)
def read_exact(stream,n):
 b=stream.read(n)
 if len(b)!=n:raise EOFError("truncated native reference")
 return b
def reference_packets(stream,*,session_id,epoch,destination_id,reference_source_id,clock_map,graph_revision=1):
 expected=None
 while True:
  header=stream.read(REF_HEADER.size)
  if not header:return
  if len(header)!=REF_HEADER.size:raise EOFError("truncated native reference header")
  host,start,n,gap=REF_HEADER.unpack(header)
  if not 1<=n<=512:raise ValueError("invalid native reference block")
  if expected is not None and start<expected:raise ValueError("native reference rewind")
  discontinuity=max(gap,0 if expected is None else start-expected)
  expected=start+n;pcm=read_exact(stream,n*8)
  if not all(math.isfinite(x[0]) for x in struct.iter_unpack('<f',pcm)):raise ValueError("nonfinite native reference")
  meta={"sessionId":session_id,"epoch":epoch,"destinationId":destination_id,"referenceSourceId":reference_source_id,"sourceClass":"intercom","referenceRole":"call-managed-graph","format":"f32le","rate":RATE,"channels":2,"frames":n,"startFrame":start,"sequence":start//512,"graphRevision":graph_revision,"clockBasis":"wasapi-call-digital-output-qpc-estimate","outputEstimateUtcMs":clock_map.to_utc_ms(host),"clockUncertaintyMs":clock_map.uncertainty_ms,"discontinuityFrames":discontinuity,"physicalVerified":False}
  yield meta,pcm

