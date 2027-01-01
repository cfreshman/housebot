"""Single RTSP demux/decode: full-rate frame counter, original depacketized encoded
packet receipts, and 2Hz unannotated JPEG derivatives for existing pose/sense.
No physical exposure or cross-sensor clock inferred. Callback owns archival IO.
"""
import base64,hashlib,io,json,math,struct,threading,time,uuid
from datetime import datetime,timezone
from fractions import Fraction
import av
from PIL import Image

def utc(ns):return datetime.fromtimestamp(ns/1e9,timezone.utc).isoformat()
def clock_pts(obj):
    tb=obj.time_base;return {'pts':obj.pts,'timeBaseNumerator':tb.numerator if tb else None,'timeBaseDenominator':tb.denominator if tb else None}
def packet_payload(items):
    out=bytearray()
    for meta,raw in items:
        h=json.dumps(meta,separators=(',',':'),allow_nan=False).encode();out.extend(struct.pack('>II',len(h),len(raw)));out.extend(h);out.extend(raw)
    return bytes(out)
class Decoder:
    def __init__(self,source,epoch,path,url,*,sample,packets,report=lambda _:None,clock=time.time_ns):
        self.source=source;self.epoch=epoch;self.path=path;self.url=url;self.sample=sample;self.packets=packets;self.report=report;self.clock=clock;self.stop=threading.Event();self.lock=threading.Lock();self.last={};self.worker=threading.Thread(target=self.run,daemon=True);self.worker.start()
    def receipt(self):
        with self.lock:return dict(self.last)
    def publish(self,doc):
        with self.lock:self.last=dict(doc)
        self.report(doc)
    def close(self):
        self.stop.set();self.worker.join(timeout=5);self.publish({**self.receipt(),'ready':False,'reason':'explicit-stop'})
    def run(self):
        deadline=time.monotonic()+12;opened=False
        while not self.stop.is_set() and time.monotonic()<deadline:
            try:
                with av.open(self.url, mode='r',options={'rtsp_transport':'tcp','rw_timeout':'2000000'},timeout=(2.0,2.0)) as c:
                    opened=True;self.consume(c);return
            except (av.FFmpegError,OSError,ValueError,RuntimeError) as e:
                if opened:break
                self.stop.wait(.25)
        if not self.stop.is_set():self.publish({**self.receipt(),'ready':False,'reason':'decoder-or-ingress-unavailable'})
    def consume(self,c):
        v=c.streams.video[0];codec=v.codec_context.name;v.codec_context.thread_count=1
        if codec not in ('h264','vp8','vp9','av1'):raise ValueError('Unsupported encoded camera codec')
        decode_epoch=uuid.uuid4().hex;frames=0;seq=0;old_sample=None;packetSeq=0;batch=[];last_packet_ns=None;last_report=0;start=time.monotonic();extradata=base64.b64encode(v.codec_context.extradata or b'').decode();t0=None
        def flush():
            nonlocal batch,t0
            if not batch:return
            raw=packet_payload(batch);last=batch[-1][0];first=batch[0][0];ns=last['receivedUtcNs'];meta={'source':self.source,'mediaType':'video-encoded-packets','observedAt':utc(ns),'startAt':utc(first['receivedUtcNs']),'endAt':utc(ns),'sha256':hashlib.sha256(raw).hexdigest(),'packetIdentity':f'{self.source}:{decode_epoch}:{first["packetSequence"]}:{last["packetSequence"]}','streamEpoch':decode_epoch,'sourceEpoch':self.epoch,'codec':codec,'codecExtradataBase64':extradata,'packetCount':len(batch),'captureClock':{'streamEpoch':decode_epoch,'sourceEpoch':self.epoch,'receivedUtcNs':ns},'worldGeometryEligible':False,'timeBasis':'Exact RTSP-depacketized encoded payloads, packet PTS/DTS and local receive timestamps; not original RTP or exposure timestamps.'};self.packets(meta,raw);batch=[];t0=None
        try:
            for p in c.demux(v):
                if self.stop.is_set():break
                ns=self.clock();raw=bytes(p)
                if raw:
                    pm={**clock_pts(p),'dts':p.dts,'duration':p.duration,'isKeyframe':bool(p.is_keyframe),'packetSequence':packetSeq,'receivedUtcNs':ns};packetSeq+=1;batch.append((pm,raw));t0=t0 or ns
                    if ns-t0>=1_000_000_000 or sum(len(x[1]) for x in batch)>1_000_000:flush()
                    last_packet_ns=ns
                for frame in p.decode():
                    if self.stop.is_set():break
                    frame_ns=self.clock();frames+=1;pts=clock_pts(frame);tb=frame.time_base
                    frame_time=float(frame.pts*tb) if frame.pts is not None and tb is not None else None
                    # Sample on presentation clock when valid, not frame count; no duplicate or synthetic frames.
                    sample_key=frame_time if frame_time is not None else frame_ns/1e9
                    if old_sample is None or sample_key<old_sample or sample_key-old_sample>=.5-1e-6:
                        old_sample=sample_key;buf=io.BytesIO();frame.to_image().save(buf,'JPEG',quality=75);image=buf.getvalue()
                        m={'source':self.source,'mediaType':'video-frame','observedAt':utc(frame_ns),'startAt':utc(frame_ns),'endAt':utc(frame_ns),'width':frame.width,'height':frame.height,'sourceFrameWidth':frame.width,'sourceFrameHeight':frame.height,'sha256':hashlib.sha256(image).hexdigest(),'packetIdentity':f'{self.source}:{decode_epoch}:sample:{seq}','archiveIndexUtc':frame_ns/1e9,'captureClock':{'streamEpoch':decode_epoch,'sourceEpoch':self.epoch,'sequence':seq,'sourcePts':pts['pts'],'sourceTimebaseNumerator':pts['timeBaseNumerator'],'sourceTimebaseDenominator':pts['timeBaseDenominator'],'receiverDecodedUtcNs':frame_ns,'lastDemuxReceiptUtcNs':last_packet_ns},'worldGeometryEligible':False,'input':'Unannotated 2Hz JPEG derivative of decoded browser WebRTC stream','timeBasis':'Native media presentation timestamp relative to stream and local decoder receipt; no physical exposure timestamp.'};seq+=1;self.sample(m,image)
                    if time.monotonic()-last_report>=.5:
                        last_report=time.monotonic();self.publish({'framesDecoded':frames,'packetsReceived':packetSeq,'receiveFps':frames/max(.001,time.monotonic()-start),'receivedAtMs':frame_ns/1e6,'observedAt':utc(frame_ns),'width':frame.width,'height':frame.height,'codec':codec,'epoch':self.epoch,'decoderEpoch':decode_epoch,'ready':True,'framePts':pts})
        finally:flush()

