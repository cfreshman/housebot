# Validated original browser ingress and native clock evidence. No spooling.
import hashlib,json,math,re,time,io
from datetime import datetime,timezone
from PIL import Image
import numpy as np
from housebot.runtime.observation import video_observation,pcm_observation
UUID=re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
KEY=re.compile(r'^[a-z][a-z0-9-]{0,31}$')
def utc(t):return datetime.fromtimestamp(t,timezone.utc).isoformat()
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def validnum(x,lo,hi):return type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi
def integer(x,lo,hi):return type(x) is int and lo<=x<=hi

def validate(db,viewer,m,body):
        src=m.get('sourceId');epoch=m.get('epoch');seq=m.get('sequence')
        if not isinstance(src,str) or not isinstance(epoch,str) or not UUID.fullmatch(epoch) or not integer(seq,0,2**53-1):raise ValueError('Invalid source stream identity')
        row=db.execute('SELECT ownerHash,kind,doc,last FROM source WHERE id=?',(src,)).fetchone()
        if not row or row[0]!=sha(viewer.encode()):raise ValueError('Source does not belong to this paired device')
        kind=row[1];doc=json.loads(row[2]);fmt=m.get('format');size=len(body)
        if not 0<size<=1_000_000 or not validnum(m.get('observedAtMs'),0,2**53-1) or not validnum(m.get('monotonicMs'),0,2**53-1):raise ValueError('Invalid capture receipt')
        if kind=='camera' and fmt=='jpeg':
            w,h=m.get('width'),m.get('height')
            if not integer(w,1,4096) or not integer(h,1,4096) or w*h>12_000_000:raise ValueError('Invalid image dimensions')
            with Image.open(io.BytesIO(body)) as im:
                if im.format!='JPEG' or im.size!=(w,h):raise ValueError('JPEG metadata mismatch')
                im.verify()
            media='video-frame';duration=0
            doc.update(width=w,height=h)
            if not doc.get('encodedVideo',{}).get('ready'):doc['transport']='paired-browser-e2e'
            extra={'width':w,'height':h,'sourceFrameWidth':w,'sourceFrameHeight':h,'input':'Unannotated browser camera JPEG; unregistered geometry'}
        elif kind=='microphone' and fmt=='f32le':
            rate,ch,count,offset=(m.get(x) for x in ('sampleRate','channels','sampleCount','sampleTime'))
            if not integer(rate,8000,192000) or not integer(ch,1,8) or not integer(count,1,32768) or not integer(offset,0,2**53-1) or len(body)!=4*count*ch:raise ValueError('PCM format mismatch')
            if not np.isfinite(np.frombuffer(body,dtype='<f4')).all():raise ValueError('Invalid native PCM')
            if doc.get('formatEpoch')==epoch and (doc.get('sampleRate')!=rate or doc.get('channels')!=ch):raise ValueError('Audio format changed within an epoch')
            doc.update(sampleRate=rate,channels=ch,formatEpoch=epoch,formatVerified=True)
            media='audio-native';duration=count/rate
            extra={'sampleRate':rate,'channels':ch,'sampleCount':count,'sampleFormat':'f32le','layout':'interleaved'}
        else:raise ValueError('This capability has no supported media ingress')
        pid=sha(canon([src,epoch,seq]));digest=sha(canon(m)+body)

        observed=time.time_ns()
        instant=observed/1e9;clock={'streamEpoch':epoch,'sequence':seq,'browserObservedAtMs':m['observedAtMs'],'browserMonotonicMs':m['monotonicMs'],'receivedUtcNs':observed}
        if kind=='microphone':clock['sampleTime']=offset
        meta={**extra,'source':src,'mediaType':media,'observedAt':utc(instant),'startAt':utc(instant-duration),'endAt':utc(instant),'sha256':sha(body),'captureClock':clock,'packetIdentity':pid,'worldGeometryEligible':False,'timeBasis':'Browser monotonic/UTC estimates and actual host receipt preserved separately; no synchronized exposure or acoustic claim.'}
        if kind=='microphone':
            meta['observation']=pcm_observation(src,src+':native-pcm',epoch,offset,offset+count,rate,
                source_domain_id=src+':'+epoch+':native-samples',arrival_ns=observed,
                arrival_domain_id='receiver-utc',evidence_id='sha256:'+meta['sha256'],capture_time=None,
                quality={'processingStage':'original-browser-native-pcm','packetIdentity':pid,
                         'browserClockDomainId':src+':'+epoch+':performance-now',
                         'browserMonotonicMs':m['monotonicMs'],'browserObservedAtMs':m['observedAtMs'],'channels':ch})

        if kind=='camera':
            meta['observation']=video_observation(src,src+':jpeg',meta['sha256'],clock,
                source_domain_id=src+':'+epoch+':performance-now',arrival_domain_id='receiver-utc')
        return src,kind,doc,pid,digest,meta
