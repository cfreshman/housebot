"""Compressed-only RTSP demux: no frame decode, no JPEG conversion on Box."""
import av,base64,hashlib,json,struct,threading,time,uuid
from datetime import datetime,timezone
from encoded_spool import CapacityError

def utc(ns):return datetime.fromtimestamp(ns/1e9,timezone.utc).isoformat()
class PacketReader:
 def __init__(self,source,epoch,path,url,spool):
  self.source=source;self.epoch=epoch;self.path=path;self.url=url;self.spool=spool;self.stop=threading.Event();self.lock=threading.Lock();self.last={};self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
 def receipt(self):
  with self.lock:return dict(self.last)
 def report(self,**r):
  with self.lock:self.last.update(r)
 def close(self):self.stop.set();self.thread.join(timeout=4);self.report(ready=False,closed=True)
 def run(self):
  deadline=time.monotonic()+10
  while not self.stop.is_set() and time.monotonic()<deadline:
   previous=self.receipt().get('packetsReceived',0)
   try:
    with av.open(self.url,mode='r',options={'rtsp_transport':'tcp','rw_timeout':'2000000'},timeout=(2,2)) as container:self.consume(container)
    reason='demux-eof'
   except (av.FFmpegError,OSError,ValueError) as e:reason=type(e).__name__
   if self.stop.is_set():break
   # A once-healthy local demux can stop long after its startup deadline.
   # Give that exact same local path its usual startup budget after real
   # packet progress. Empty reconnects do not extend the deadline. No new
   # WHIP source, status acknowledgement or change to session expiry.
   if self.receipt().get('packetsReceived',0)>previous:deadline=time.monotonic()+10
   self.report(ready=False,reason=reason)
   self.stop.wait(.2)
 def consume(self,c):
  # Packet indices remain per-demux. The control receipt counts the whole
  # authorized session, including packets before a same-path reconnect.
  previous=self.receipt()
  initial_packets=previous.get('packetsReceived',0)
  initial_bytes=previous.get('encodedPayloadBytes',0)
  initial_gaps=previous.get('archiveGaps',0)
  v=c.streams.video[0];codec=v.codec_context.name;extra=base64.b64encode(v.codec_context.extradata or b'').decode();demux_epoch=uuid.uuid4().hex;batch=[];packet_seq=0;total_bytes=0;last_ns=0;batch_bytes=0;start=time.monotonic();gaps=[]
  def flush():
   nonlocal batch,batch_bytes
   if not batch:return
   body=bytearray();first=batch[0][0];last=batch[-1][0]
   for m,b in batch:
    h=json.dumps(m,separators=(',',':')).encode();body.extend(struct.pack('>II',len(h),len(b)));body.extend(h);body.extend(b)
   body=bytes(body);identity=f'{self.source}:{demux_epoch}:{first["packetSequence"]}:{last["packetSequence"]}';meta={'source':self.source,'mediaType':'video-encoded-packets','sourceEpoch':self.epoch,'streamEpoch':demux_epoch,'packetIdentity':identity,'sha256':hashlib.sha256(body).hexdigest(),'codec':codec,'codecExtradataBase64':extra,'packetCount':len(batch),'startAt':utc(first['receivedUtcNs']),'endAt':utc(last['receivedUtcNs']),'archiveIndexUtc':last['receivedUtcNs']/1e9,'timeBasis':'Exact RTSP-depacketized payload, native PTS/DTS, receiver wall time; not synchronized exposure.'}
   try:self.spool.add(meta,body)
   except CapacityError:
    gap={'identity':identity,'packetCount':len(batch),'startAt':meta['startAt'],'endAt':meta['endAt'],'reason':'encoded spool capacity'};gaps.append(gap)
    if hasattr(self.spool,'record_gap'):self.spool.record_gap(gap)
   batch=[];batch_bytes=0
  try:
   for p in c.demux(v):
    if self.stop.is_set():break
    raw=bytes(p)
    if not raw:continue
    ns=time.time_ns();tb=p.time_base;pm={'packetSequence':packet_seq,'pts':p.pts,'dts':p.dts,'duration':p.duration,'timeBaseNumerator':tb.numerator if tb else None,'timeBaseDenominator':tb.denominator if tb else None,'isKeyframe':bool(p.is_keyframe),'receivedUtcNs':ns};batch.append((pm,raw));packet_seq+=1;total_bytes+=len(raw);batch_bytes+=len(raw);last_ns=ns
    if ns-batch[0][0]['receivedUtcNs']>=1_000_000_000 or batch_bytes>=1_000_000:flush()
    self.report(ready=True,epoch=self.epoch,codec=codec,width=v.codec_context.width or None,height=v.codec_context.height or None,packetsReceived=initial_packets+packet_seq,encodedPayloadBytes=initial_bytes+total_bytes,reason=None,packetRate=packet_seq/max(.1,time.monotonic()-start),receivedAtMs=ns/1e6,observedAt=utc(ns),continuousDecodeCalls=0,spoolBytes=self.spool.bytes,archiveGaps=initial_gaps+len(gaps))
  finally:flush()

