"""Future compressed transport archive codec. Per-frame original source clock/receipt remains authoritative."""
import hashlib,io,json,os,time,math
from pathlib import Path
from fractions import Fraction
import av
from PIL import Image
def digest(b):return hashlib.sha256(b).hexdigest()
def file_sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def encode(rows,output,index,*,fps=10,width=640,quality=25):
    if not rows or not 0<fps<=30 or not 160<=width<=1920 or not 15<=quality<=35:raise ValueError('invalid archive codec plan')
    output=Path(output);index=Path(index)
    if output.exists() or index.exists():raise FileExistsError('immutable derivative already exists')
    if any(y[0]<=x[0] for x,y in zip(rows,rows[1:])):raise ValueError('nonmonotonic selected original observations')
    selected=[];last=None
    for t,m,b in rows:
        # Select actual source frames; never synthesize or duplicate frames to hit target FPS.
        if last is not None and t-last<1/fps-.000001:continue
        if not m.get('captureClock') or not m.get('nativeTransport'):raise ValueError('missing original presentation/receive provenance')
        if digest(b)!=m['sha256']:raise ValueError('source decoded image integrity failure')
        selected.append((t,m,b));last=t
    if not selected:raise ValueError('no selected observations')
    first=selected[0][1];target_h=max(2,round(first['height']*width/first['width']/2)*2)
    outtmp=output.with_suffix('.part.mkv');itmp=index.with_suffix('.part.json');receipts=[]
    try:
        with av.open(str(outtmp),'w',format='matroska') as container:
            stream=container.add_stream('libx264',rate=fps);stream.width=width;stream.height=target_h;stream.pix_fmt='yuv420p'
            stream.options={'crf':str(quality),'preset':'fast','bf':'0','g':str(fps*2),'threads':'1'}
            stream.codec_context.thread_count=1
            for i,(t,m,b) in enumerate(selected):
                with Image.open(io.BytesIO(b)) as im:image=im.convert('RGB').resize((width,target_h),Image.Resampling.LANCZOS)
                frame=av.VideoFrame.from_image(image);frame.pts=i;frame.time_base=Fraction(1,fps)
                for packet in stream.encode(frame):container.mux(packet)
                receipts.append({'index':i,'originalReceivedAt':t,'source':m['source'],'observedAt':m['observedAt'],'sourceFrameWidth':m['width'],'sourceFrameHeight':m['height'],'originalCaptureClock':m['captureClock'],'originalNativeTransport':m['nativeTransport'],'decodedSourceImageSha256':m['sha256']})
            for packet in stream.encode():container.mux(packet)
        # Verify actual decoder frame count, dimensions and unique monotonic presentation times.
        actual=[]
        with av.open(str(outtmp),'r') as c:
            v=c.streams.video[0];v.thread_count=1
            for f in c.decode(v):
                if f.pts is None or f.time_base is None or f.width!=width or f.height!=target_h:raise ValueError('invalid derivative presentation clock')
                tb=Fraction(f.time_base);actual.append((int(f.pts),tb.numerator,tb.denominator))
        if len(actual)!=len(receipts) or any(Fraction(b[0]*b[1],b[2])<=Fraction(a[0]*a[1],a[2]) for a,b in zip(actual,actual[1:])):raise ValueError('derivative frame mapping mismatch')
        for r,(pts,n,d) in zip(receipts,actual):r.update(encodedPts=pts,encodedTimebaseNumerator=n,encodedTimebaseDenominator=d)
        doc={'schema':1,'source':first['source'],'codec':'h264','container':'matroska','targetWidth':width,'targetHeight':target_h,'targetFps':fps,'crf':quality,'frameCount':len(receipts),'encodedSha256':file_sha(outtmp),'firstReceivedAt':receipts[0]['originalReceivedAt'],'lastReceivedAt':receipts[-1]['originalReceivedAt'],'frames':receipts,'basis':'Derivative playback only; original source PTS and datagram receipt remain authoritative. Encoded presentation clock is synthetic playback order, never physical timing.'}
        with itmp.open('w',encoding='utf8') as f:json.dump(doc,f,separators=(',',':'));f.flush();os.fsync(f.fileno())
        with outtmp.open('rb') as f:os.fsync(f.fileno())
        os.replace(outtmp,output);os.replace(itmp,index)
        return doc
    finally:
        for f in (outtmp,itmp):
            if f.exists():f.unlink()
def decode(output,index,start,end,source):
    output=Path(output);index=Path(index);doc=json.loads(index.read_text(encoding='utf8'))
    if doc.get('schema')!=1 or doc.get('source')!=source or file_sha(output)!=doc.get('encodedSha256'):raise ValueError('archive derivative hash/source mismatch')
    rows=doc.get('frames',[])
    if len(rows)!=doc.get('frameCount'):raise ValueError('archive sidecar frame count mismatch')
    by_pts={Fraction(x['encodedPts']*x['encodedTimebaseNumerator'],x['encodedTimebaseDenominator']):x for x in rows}
    if len(by_pts)!=len(rows):raise ValueError('duplicate encoded presentation clock')
    out=[];seen=set()
    with av.open(str(output),'r') as c:
        video=c.streams.video[0];video.thread_count=1
        for f in c.decode(video):
            if f.pts is None or f.time_base is None:raise ValueError('missing encoded frame clock')
            key=Fraction(f.pts)*Fraction(f.time_base);r=by_pts.get(key)
            if r is None or key in seen:raise ValueError('unexpected duplicate or unmapped encoded frame')
            seen.add(key);t=r['originalReceivedAt']
            if not start<=t<=end:continue
            im=f.to_image().convert('RGB');buf=io.BytesIO();im.save(buf,'JPEG',quality=85);jpg=buf.getvalue();sha=digest(jpg)
            meta={'source':source,'mediaType':'video-frame','observedAt':r['observedAt'],'width':im.width,'height':im.height,'sourceFrameWidth':r['sourceFrameWidth'],'sourceFrameHeight':r['sourceFrameHeight'],'sha256':sha,'frameVersion':'transport-derivative:'+doc['encodedSha256']+':'+str(r['index']),'qualityTier':'archive-transport-derivative','archiveDerivation':{'codec':'h264','crf':doc['crf'],'targetFps':doc['targetFps'],'encodedSha256':doc['encodedSha256'],'encodedPts':r['encodedPts'],'lossy':True},'nativeTransport':r['originalNativeTransport'],'captureClock':r['originalCaptureClock'],'worldGeometryEligible':False,'imageCoordinateUnits':'normalized parent [0,1]','timeBasis':'Original datagram receive timestamp, original source PTS preserved; derivative playback clock not capture time.'}
            out.append((t,meta,jpg))
    if len(seen)!=len(rows):raise ValueError('archive derivative decode incomplete')
    return out

