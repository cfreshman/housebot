"""Recover the exact broker JPEG from archived transport only under an original hash witness.

No camera access, network input, archive mutation, extra file, or inferred calibration.
"""
from collections import defaultdict
from contextlib import closing
from fractions import Fraction
from pathlib import Path
import hashlib,io,json,os,re,shutil,sqlite3,struct,subprocess,time
import sensor_archive as archive
from sample_lineage import us
from local_clip_broker import MAX_SECONDS

# transport_archive.py schema 1. Original datagram UTC ns, monotonic ns, file byte offset and length.
_ENTRY=struct.Struct('<QQQI')
_NAME=re.compile(r'camera-(\d{10})-([0-9a-f]{32})\.json$')
_METHOD='ts-broker-jpeg-82-v1'

def directory(state,source):
    root=archive.policy(state)
    if not root or not isinstance(source,str)or not re.fullmatch('[A-Za-z0-9_-]{1,80}',source):return None
    parent=(root/'transport').resolve()
    d=(parent/source).resolve()
    return d if parent.parent==root and d.parent==parent and d.is_dir() else None

def minutes(d,a,b):
    if d is None:return
    for minute in range(int(a//60),int(b//60)+1):
        for f in d.glob('camera-%010d-*.json'%minute):
            match=_NAME.fullmatch(f.name)
            if not match or f.resolve().parent!=d:continue
            yield minute,f,match.group(2)

def missing_slots(state,src,start,end,available):
    """Look only in eligible transport minutes and bins without a normal sample."""
    import history_sensor as hist
    d=directory(state,src);file=Path(state)/'observations.sqlite'
    first=max(start,time.time()-archive.WEEK)
    if first>=end or not d or not file.is_file():return
    keys={int(p.name[7:17])for p in d.glob('camera-*.json')if _NAME.fullmatch(p.name)}
    if not keys:return
    with closing(hist.ro(file))as db:
        for minute in sorted(keys):
            lo=max(first,minute*60);hi=min(end,(minute+1)*60)
            if hi<=lo:continue
            for i in range(int((lo-start)//MAX_SECONDS),int((hi-start-.000001)//MAX_SECONDS)+1):
                if (i,src,'archive-video') in available:continue
                left=hist.when(max(lo,start+i*MAX_SECONDS));right=hist.when(min(hi,start+(i+1)*MAX_SECONDS))
                if db.execute("SELECT 1 FROM observations WHERE source=? AND kind='pose' AND observed_at>=? AND observed_at<? LIMIT 1",
                              (src,left,right)).fetchone():yield i

def _read(p,doc,a,b,locations=None):
    # Read only a contiguous, fully published prefix of one retained file.
    idx=p.with_suffix('.idx');ts=p.with_suffix('.ts')
    if any(f.resolve().parent!=p.parent for f in (idx,ts)):return
    count=doc['datagrams'];total=doc['bytes']
    if count<=0 or total<=0 or count*_ENTRY.size>idx.stat().st_size or total>ts.stat().st_size:return
    with idx.open('rb')as f:raw=f.read(count*_ENTRY.size)
    if len(raw)!=count*_ENTRY.size:return
    start=None;end=0;low=int(a*1e9);high=int(b*1e9)
    for stamp,mono,offset,length in _ENTRY.iter_unpack(raw):
        if not low<=stamp<high:continue
        if start is None:start=offset
        elif offset!=end:return
        if locations is not None:locations.append((offset-start,stamp,mono,length))
        end=offset+length
    if start is None or not start<end<=total:return
    with ts.open('rb')as f:
        f.seek(start);chunk=f.read(end-start)
    if len(chunk)==end-start:return chunk

def _streams(d,src,a,b,*,locations=False):
    epochs=defaultdict(list)
    for minute,p,epoch in minutes(d,a,b):
        try:
            doc=json.loads(p.read_bytes())
            if (doc['schema'],doc['source'],doc['transportEpoch'],doc['minute'])!=(1,src,epoch,minute):continue
            points=[] if locations else None
            chunk=_read(p,doc,a,b,points)
            if chunk:epochs[epoch].append((minute,chunk,points))
        except (OSError,KeyError,ValueError,TypeError,struct.error):continue
    for epoch,parts in epochs.items():
        data=b''.join(raw for _,raw,_ in sorted(parts))
        if not locations:
            yield epoch,data
            continue
        index=[];base=0
        for minute,raw,points in sorted(parts):
            index.extend((base+i,at,mono,n)for i,at,mono,n in points)
            base+=len(raw)
        yield epoch,data,index

def _decode(data,pts,w,h):
    """The source used this RGB scale and JPEG recipe. Other encoders must pass the same digest."""
    import av,cv2
    exe=shutil.which('ffmpeg')
    if not exe:return
    vf="select='"+'+'.join('eq(pts,%d)'%t for t in sorted(pts))+"',scale=%d:%d"%(w,h)
    args=[exe,'-hide_banner','-loglevel','error','-nostdin','-threads','1','-f','mpegts',
          '-flags','low_delay','-copyts','-protocol_whitelist','pipe','-i','pipe:0','-an','-sn','-dn',
          '-filter_threads','1','-vf',vf,'-frames:v',str(len(pts)),'-fps_mode','passthrough',
          '-enc_time_base','1:90000','-pix_fmt','rgb24','-c:v','rawvideo','-f','nut','pipe:1']
    # The transport is local. Do not feed the decoder any path or URL from an observation.
    result=subprocess.run(args,input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=60,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)|getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0))
    if result.returncode or not result.stdout:return
    with av.open(io.BytesIO(result.stdout),mode='r',format='nut')as c:
        video=c.streams.video[0];video.codec_context.thread_count=1
        for f in c.decode(video):
            if f.pts is None or not f.time_base or (f.width,f.height)!=(w,h):continue
            tag=f.pts*f.time_base*90000
            if tag.denominator!=1 or int(tag)not in pts:continue
            rgb=f.to_ndarray(format='rgb24')
            ok,jpeg=cv2.imencode('.jpg',cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR),[cv2.IMWRITE_JPEG_QUALITY,82])
            if ok:yield int(tag),jpeg.tobytes()

def _target(v):
    c=v.get('captureClock')or v.get('clock')or{}
    values=[c.get(k)for k in ('sourcePts','sourceTimebaseNumerator','sourceTimebaseDenominator')]
    if not all(type(x)is int for x in values)or min(values[1:])<=0 or not c.get('transportEpoch')or not c.get('decoderEpoch'):return
    if c.get('decodedArrivalAt')!=v['observedAt']:return
    point=Fraction(values[0]*values[1]*90000,values[2])
    if point.denominator!=1:return
    digest=v.get('parentSha256')or v.get('sha256')
    if not digest or not re.fullmatch('[a-f0-9]{64}',digest):return
    size=(v.get('region')or{}).get('parentSize')or[v['width'],v['height']]
    if len(size)!=2 or not all(type(x)is int and x>0 for x in size):return
    return int(point),digest,tuple(size),c

def identity(v):
    return v['source'],v['observedAt'],v.get('parentSha256')or v.get('sha256')

def recover(state,views,allowed):
    """Return original JPEG bytes in memory keyed by source, time and original hash."""
    import sensory_workspace as sw
    grouped=defaultdict(list);found={}
    now=time.time()
    for v in views:
        src=v['source'];sw._scope([src],allowed)
        t=us(v['observedAt'])/1e6
        if not now-archive.WEEK<=t<=now or v.get('legacyArchiveInput')or v.get('annotated'):continue
        if not directory(state,src):continue
        target=_target(v)
        if target:
            pts,sha,size,c=target
            grouped[src,size].append((t,pts,sha,v,c))
    for (src,(w,h)),group in grouped.items():
        ordered=sorted(group,key=lambda z:z[0]);pos=0
        while pos<len(ordered):
            first=pos
            while pos<len(ordered)and ordered[pos][0]-ordered[first][0]<MAX_SECONDS:pos+=1
            part=ordered[first:pos]
            # Roll back before the first target so that an earlier keyframe can be decoded.
            d=directory(state,src)
            if not d:continue
            todo=defaultdict(list)
            for row in part:todo[row[1]].append(row)
            for epoch,data in _streams(d,src,max(time.time()-archive.WEEK,part[0][0]-3),part[-1][0]+1):
                try:
                    for pts,raw in _decode(data,todo,w,h):
                        sha=hashlib.sha256(raw).hexdigest()
                        for t,_,expected,v,c in todo.get(pts,[]):
                            if sha!=expected or t<time.time()-archive.WEEK or directory(state,src)!=d:continue
                            prior=v.get('transportReplay')
                            if prior and (prior.get('method')!=_METHOD or prior.get('archiveEpoch')!=epoch):continue
                            meta=dict(source=src,observedAt=v['observedAt'],sha256=sha,mediaType='video-frame',width=w,height=h,
                               frameVersion=v['observedAt']+':'+sha, timeBasis='Archived decoded receiver arrival. Source PTS is relative.',
                               imageCoordinateUnits='normalized parent [0,1]',
                               captureClock=c,lensEpoch=v.get('lensEpoch'),worldGeometryEligible=False,
                               transportReplay=dict(method=_METHOD,archiveEpoch=epoch,sourcePts90k=pts,verifiedParentSha256=sha))
                            found[identity(v)]=(meta,raw)
                except (ImportError,OSError,ValueError,subprocess.SubprocessError):continue
    return found

def witnessed(state,source,left,right,allowed,have):
    """Frame references actually observed at the time, even if the sampled JPEG store missed a write."""
    import history_sensor as hist,sensory_workspace as sw
    sw._scope([source],allowed)
    start=max(left,time.time()-archive.WEEK);file=Path(state)/'observations.sqlite'
    if start>=right or not file.is_file()or not directory(state,source):return []
    occupied={us(m['observedAt'])for m in have}
    targets=[]
    with closing(hist.ro(file))as db:
        sql="SELECT observed_at,payload FROM observations WHERE source=? AND kind='pose' AND observed_at>=? AND observed_at<? ORDER BY observed_at"
        for stamp,record in db.execute(sql,(source,hist.when(start-.000001),hist.when(right+.000001))):
            if us(stamp)in occupied or not start<=us(stamp)/1e6<right:continue
            try:
                item=json.loads(record)
                if not item.get('brokerFrameSha256'):continue
                targets.append(dict(source=source,observedAt=stamp,sha256=item['brokerFrameSha256'],captureClock=item.get('captureClock'),
                                 width=item['frame_width'],height=item['frame_height']))
            except (ValueError,KeyError,TypeError):continue
    values=defaultdict(list)
    for m,b in recover(state,targets,allowed).values():values[us(m['observedAt'])].append(m)
    return [x[0]for x in values.values()if len(x)==1]
