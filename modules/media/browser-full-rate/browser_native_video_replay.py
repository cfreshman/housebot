"""Exact browser packet-archive replay; derived JPEGs are never original samples."""
import base64,hashlib,io,json,struct,time,uuid
from datetime import datetime,timezone
from fractions import Fraction
from pathlib import Path
import sys,av
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'question-loop-stage'))
from sensor_archive import archived,WEEK

def unpack(raw):
    pos=0
    while pos<len(raw):
        if len(raw)-pos<8:raise ValueError('Incomplete packet record')
        n,b=struct.unpack_from('>II',raw,pos);pos+=8
        if not 0<n<=16384 or not 0<b<=2_000_000 or pos+n+b>len(raw):raise ValueError('Packet record bounds')
        m=json.loads(raw[pos:pos+n]);pos+=n;payload=raw[pos:pos+b];pos+=b;yield m,payload

def frames(state,source,start,end,sample_hz=None):
    if not 0<end-start<=10 or start<time.time()-WEEK:return []
    if sample_hz is not None and not 0<sample_hz<=60:raise ValueError('sample rate')
    groups={}
    for _,m,raw in archived(state,source,start-10,end+2,'video-encoded-packets'):
        if m.get('source')!=source or m.get('codec') not in ('h264','vp8','vp9','av1'):continue
        try:records=list(unpack(raw));assert len(records)==m['packetCount']
        except (ValueError,KeyError,AssertionError):continue
        groups.setdefault(m['streamEpoch'],[]).extend((m,p,b) for p,b in records)
    result=[]
    for epoch,rows in groups.items():
        rows.sort(key=lambda x:x[1]['packetSequence']);ctx=None;receipts={};previous=None;last_sample=None
        def render(frame):
            nonlocal last_sample
            if frame.pts is None:return
            tb=frame.time_base or fallback_tb
            if tb is None:return
            key=Fraction(frame.pts)*tb;r=receipts.get(key)
            if r is None:return
            _,pm=r;ns=pm['receivedUtcNs'];t=ns/1e9
            if not start<=t<=end or (sample_hz and last_sample is not None and t-last_sample<1/sample_hz-1e-6):return
            last_sample=t;b=io.BytesIO();frame.to_image().save(b,'JPEG',quality=75);raw=b.getvalue();meta={'source':source,'observedAt':datetime.fromtimestamp(t,timezone.utc).isoformat(),'sha256':hashlib.sha256(raw).hexdigest(),'width':frame.width,'height':frame.height,'sourceFrameWidth':frame.width,'sourceFrameHeight':frame.height,'mediaType':'video-frame','frameVersion':f'browser-replay:{epoch}:{frame.pts}:{tb}:{hashlib.sha256(raw).hexdigest()}','replayOrigin':'archived-browser-coded-packet-redecode','originalSampledJpeg':False,'imageCoordinateUnits':'normalized parent [0,1]','worldGeometryEligible':False,'qualityTier':'query-derived-native-replay','captureClock':{'streamEpoch':epoch,'sourcePts':frame.pts,'sourceTimebaseNumerator':tb.numerator,'sourceTimebaseDenominator':tb.denominator,'packetSequence':pm['packetSequence'],'receivedUtcNs':ns},'timeBasis':'Matched archived browser coded packet PTS/receipt; not physical exposure time or original sampled JPEG.'};result.append((t,meta,raw))
        for m,pm,raw in rows:
            seq=pm['packetSequence']
            if previous is not None and seq!=previous+1:ctx=None;receipts={}
            previous=seq
            if ctx is None:
                if not pm['isKeyframe']:continue
                ctx=av.CodecContext.create(m['codec'],'r');ctx.extradata=base64.b64decode(m['codecExtradataBase64']);ctx.thread_count=1
            if pm['timeBaseNumerator'] is None or pm['timeBaseDenominator'] is None:continue
            fallback_tb=Fraction(pm['timeBaseNumerator'],pm['timeBaseDenominator']);p=av.Packet(raw);p.pts=pm['pts'];p.dts=pm['dts'];p.duration=pm['duration'];p.time_base=fallback_tb
            if p.pts is not None:receipts[Fraction(p.pts)*fallback_tb]=(m,pm)
            try:
                for frame in ctx.decode(p):render(frame)
            except av.FFmpegError:ctx=None;receipts={}
        if ctx:
            try:
                for frame in ctx.decode(None):render(frame)
            except av.FFmpegError:pass
    return sorted(result,key=lambda r:r[0])
