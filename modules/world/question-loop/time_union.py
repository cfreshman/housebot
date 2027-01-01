"""Literal RGB maximum over a requested interval. No model or live acquisition."""
import time,math,hashlib,json
from collections import Counter
import cv2
import numpy as np
import history_sensor as history
import local_clip_broker as ring
import sensor_archive as archive
import sensory_workspace as sw
from sample_lineage import us
from video_clocks import GAP

cv2.setNumThreads(1)
VERSION='rgb-lighten-v1'
NOTE=('Each output pixel is the maximum of each RGB channel over the listed observations. '
      'This combines different times and can create colors no single frame contained. '
      'Stationary features and bright trails remain visible. Dark motion may disappear. '
      'No ordering, identity, continuous presence, depth or trajectory follows from a trail.')
MAX_WORK_SECONDS=80.

def iso(t):return history.when(t)
def _box(region,w,h):
    if region is None:return [0,0,w,h]
    x,y,r,b=region
    return [math.floor(x*w),math.floor(y*h),math.ceil(r*w),math.ceil(b*h)]

def _range(state,src,a,b,mode):
    if mode=='sampled':
        rows=ring.samples(state,src,a,b,'video-frame')
    else:
        from native_video_replay import native_frames
        rows=native_frames(state,src,a,b,sample_hz=None)
    # Source index reads may include both sides of a boundary. Own the left endpoint.
    low=round(a*1e6);high=round(b*1e6)
    for t,m,data in rows:
        if m['source']!=src or m.get('mediaType')!='video-frame' or ring.digest(data)!=m['sha256']:
            raise ValueError('camera frame identity changed')
        stamp=us(m['observedAt'])
        if low<=stamp<high:yield stamp,m,data

def _raster(data,shape,box):
    x=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR|cv2.IMREAD_IGNORE_ORIENTATION)
    if x is None or x.shape[:2]!=(shape[1],shape[0]):raise ValueError('raster dimensions changed')
    l,t,r,b=box
    return x[t:b,l:r]

def _png(bgr):
    ok,png=cv2.imencode('.png',bgr,[cv2.IMWRITE_PNG_COMPRESSION,2])
    if not ok:raise ValueError('cannot encode RGB result')
    return png.tobytes()

def _member(m):
    clock=m.get('captureClock')or{}
    rec={'observedAt':m['observedAt'],'sha256':m['sha256']}
    for key in ('transportEpoch','decoderEpoch','sourcePts','sourceTimebaseNumerator','sourceTimebaseDenominator','streamEpoch',
                'sequence','browserMonotonicMs','ptsValue','ptsTimescale'):
        if key in clock:rec[key]=clock[key]
    for key in ('registrationGeneration','lensEpoch','packetIdentity','replayOrigin'):
        if key in m and isinstance(m[key],str):rec[key]=m[key]
    if clock.get('streamEpoch')and 'receivedUtcNs' in clock:rec['receivedUtcNs']=str(clock['receivedUtcNs'])
    if m.get('nativeTransport'):
        rec['packetUtcNs']=str(m['nativeTransport']['receivedUtcNs'])
    return rec

def _empty(src,size,box,mode,first):
    return dict(src=src,size=size,box=box,mode=mode,prior=None,prev=None,pixels=None,records=[],
        stat=dict(frames=0,first=None,last=None,registered=0,changes={},largestGapMs=0.,longestGap=None,
                  gapsOver1_5s=0,firstRequested=first,unreadable=0),version={})

def _gap(stats,a,b):
    ms=(us(b)-us(a))/1000.
    if ms>stats['largestGapMs']:stats.update(largestGapMs=ms,longestGap=[a,b])
    if ms>float(GAP*1000):stats['gapsOver1_5s']+=1

def _apply(acc,m,data):
    stat=acc['stat'];entry=_member(m);instant=entry['observedAt']
    if acc['prev'] and (us(instant),entry['sha256'],entry.get('packetIdentity'))==(
            us(acc['prev']['observedAt']),acc['prev']['sha256'],acc['prev'].get('packetIdentity')):return
    if stat['last'] and us(instant)<us(stat['last']):raise ValueError('nonchronological camera records')
    try:pixels=_raster(data,acc['size'],acc['box'])
    except (cv2.error,ValueError):
        stat['unreadable']+=1;return
    if acc['pixels'] is None:acc['pixels']=pixels.copy()
    else:np.maximum(acc['pixels'],pixels,out=acc['pixels'])
    _gap(stat,stat['last']or stat['firstRequested'],instant)
    stat['frames']+=1;stat['first']=stat['first']or instant;stat['last']=instant
    stat['registered']+=int(bool(entry.get('registrationGeneration')))
    for name in ('registrationGeneration','lensEpoch','transportEpoch','decoderEpoch','streamEpoch'):
        if name not in entry:continue
        if name in acc['version']and entry[name]!=acc['version'][name]:
            stat['changes'][name]=stat['changes'].get(name,0)+1
            entry.setdefault('changed',[]).append(name)
        acc['version'][name]=entry[name]
    acc['prev']=entry;acc['records'].append(entry)

def _write(state,store,db,allowed,job,through,buckets):
    # Immutable request pages link to their preceding partials. The images are
    # transient. The retained record is the input list, identity and measurement.
    finished=through>=job['endUs']
    items=[];ready=[]
    for key,acc in sorted(buckets.items()):
        if acc['pixels']is None:continue
        stat=acc['stat'];right=iso(through/1.e6)
        stats={**stat,'changes':dict(stat['changes'])}
        _gap(stats,stat['last'],right)
        rgb=hashlib.sha256(cv2.cvtColor(acc['pixels'],cv2.COLOR_BGR2RGB).tobytes()).hexdigest()
        image=_png(acc['pixels']);digest=ring.digest(image)
        counts=dict(operation=VERSION,frameSet=acc['mode'],measuredThrough=right,completeWindow=finished,
                    requested=job['window'],parentSize=list(acc['size']),pixelBounds=acc['box'],
                    rgbSha256=rgb,**stats)
        group=sw._sha([VERSION,acc['src'],counts,acc['prior'],acc['records']])
        counts['membershipSha256']=group
        ready.append((acc,counts,image,digest))
    rid=sw._sha([VERSION,job,through,[(x[1]['membershipSha256'],x[3])for x in ready]])
    times=[s['last']for _,s,_,_ in ready]
    end=max(times,key=us) if times else iso(through/1.e6)
    sources=job['sources']
    sw._scope(sources,allowed)
    req=sw.envelope('time-union',rid,sources,end,interval={'startAt':job['window']['startAt'],'endAt':iso(through/1e6)})
    req['selection']=job;req['throughUs']=through
    answers=[]
    with sw.connection(store,True)as c:
        for i,(acc,summary,raw,digest) in enumerate(ready):
            src=acc['src'];shape=list(acc['size']);l,t,r,b=acc['box'];stat=acc['stat']
            span=dict(startAt=stat['first'],endAt=stat['last'])
            v=dict(source=src,width=r-l,height=b-t,observedAt=stat['last'],sha256=digest,
                   frameVersion=VERSION+':'+summary['membershipSha256'],format='time-union',
                   mimeType='image/png',derived=True,annotated=False,worldGeometryEligible=False,
                   timeBasis=NOTE,observationInterval=span,derivation=dict(format='time-union',measurement=summary))
            if acc['box']!=[0,0,*shape]:
                v['region']=dict(space='normalized-parent-image',parentSize=shape,pixelBounds=acc['box'],
                     normalized=[l/shape[0],t/shape[1],r/shape[0],b/shape[1]],worldProjectionVerified=False)
            until=min(time.time()+3600.,history.seconds(stat['first'])+archive.retention(state,ring.RETENTION))
            if until<=time.time():raise ValueError('original interval expired during processing')
            c.execute('insert into transient values(?,?,?) on conflict(digest) do update set expires=max(expires,excluded.expires)',(digest,until,raw))
            payload=dict(view=v,records=acc['records'],stats=stat,lastVersion=acc['version'],lastMember=acc['prev'],
                         previous=acc['prior'])
            item=sw.add(c,req,'time-union',i,payload,source=src,observed_at=stat['last'],interval=span,
                    parents=[acc['prior']]if acc['prior']else [],basis=NOTE,frameCount=stat['frames'],
                    sampleSha256=digest,timeUnion=summary,**sw.sensor_view(v))
            items.append(item);req['observations'].append(sw.compact(item));req['evidenceIds'].extend(item['evidenceIds'])
            ref=dict(artifactId=item['artifactId'],format='original')
            answers.append(dict(source=src,artifactId=item['artifactId'],evidenceIds=item['evidenceIds'],
                  interval=span,measurement=summary,original=ref,visionArgs=dict(references=[ref])))
        sw.finish(c,req,NOTE)
    if db and items:sw._new_evidence(db,store,items,allowed)
    available={v['source']for v in answers}
    out=dict(status='ok'if answers or not finished else'unavailable',kind='time-union',newObservation=False,meaning=NOTE,
        senseRequestId=rid,window=job['window'],processedThrough=iso(through/1e6),completeWindow=finished,
        sources=sources,artifactIds=req['artifactIds'],evidenceIds=req['evidenceIds'],result=answers,
        noFramesFrom=[s for s in sources if s not in available],total=len(answers))
    if not finished:
        out['nextPage']=dict(kind='time-union',sources=sources,timeRange=job['window'],frameSet=job['frameSet'],unionCursor=rid)
        if job['region']is not None:out['nextPage']['region']=job['region']
    if not answers:out['reason']='No retained pictures were verified in the part examined.'
    return out

def recover(state,c,item,allowed):
    """If the transient PNG expired, require every selected frame and the original output digest."""
    src=item['source'];sw._scope([src],allowed)
    deadline=history.seconds(item['interval']['startAt'])+archive.retention(state,ring.RETENTION)
    if time.time()>=deadline:return None
    shape=tuple(item['parentSize']);box=item['bounds'];mode=item['timeUnion']['frameSet']
    accum=_empty(src,shape,box,mode,item['timeUnion']['firstRequested'])
    stack=[];seen=set();cur=item
    while cur:
        if cur['artifactId']in seen or cur['kind']!='time-union'or cur['source']!=src:return None
        seen.add(cur['artifactId']);stack.append(cur['payload']['records'])
        parent=cur['payload']['previous']
        cur=sw._artifact(c,parent,allowed)if parent else None
    for part in reversed(stack):
        pos=0
        while pos<len(part):
            at=us(part[pos]['observedAt']);stop=pos+1
            while stop<len(part)and us(part[stop]['observedAt'])-at<(2 if mode=='native'else 20)*1e6:stop+=1
            expected=part[pos:stop]
            samples={(m['observedAt'],m['sha256'],m.get('packetIdentity')):(m,raw)for _,m,raw in
                     _range(state,src,at/1e6,(us(expected[-1]['observedAt'])+1)/1e6,mode)}
            for ref in expected:
                choice=samples.get((ref['observedAt'],ref['sha256'],ref.get('packetIdentity')))
                if not choice:return None
                m,raw=choice
                for k,val in ref.items():
                    if k not in ('changed','registrationGeneration') and _member(m).get(k)!=val:return None
                _apply(accum,m,raw)
            pos=stop
    if accum['stat']['frames']!=item['frameCount'] or time.time()>=deadline:return None
    png=_png(accum['pixels'])
    return png if ring.digest(png)==item['sampleSha256']else None


def selection_args(store,args,allowed):
    # An artifact's span records first and last observations. The query that
    # produced it has the actual half-open search window and crop.
    selector={k:args[k]for k in ('artifactId','senseRequestId')if args.get(k)}
    if len(selector)!=1 or args.get('timeRange'):return args
    with sw.connection(store)as c:
        if 'artifactId'in selector:
            try:item=sw._artifact(c,selector['artifactId'],allowed,known_at=args.get('knownAt'))
            except ValueError as exc:
                if str(exc)!='unknown or damaged sensory reference':raise
                return args
            if item.get('kind')!='time-union':return args
            req=sw._request(c,item['senseRequestId'],allowed,known_at=args.get('knownAt'))
            sources=[item['source']]
        else:
            try:req=sw._request(c,selector['senseRequestId'],allowed,known_at=args.get('knownAt'))
            except ValueError as exc:
                if str(exc)!='unknown or damaged sensory reference':raise
                return args
            if req['kind']!='time-union':return args
            sources=req['sources']
    prior=req['selection']
    new={k:v for k,v in args.items()if k not in selector}
    new.update(timeRange={'startAt':prior['window']['startAt'],'endAt':iso(req['throughUs']/1.e6)})
    new.setdefault('sources',sources)
    new.setdefault('region',prior['region'])
    new.setdefault('frameSet',prior['frameSet'])
    return new

def _open_previous(state,store,allowed,token,job):
    buckets={}
    with sw.connection(store)as c:
        req=sw._request(c,token,allowed)
        if req.get('kind')!='time-union' or req.get('selection')!=job:raise ValueError('union selection changed')
        for key in req['artifactIds']:
            item=sw._artifact(c,key,allowed)
            if item['kind']!='time-union':raise ValueError('invalid time union')
            p=item['payload'];v=p['view'];source=item['source'];shape=tuple(item['parentSize'])
            _,image=sw._load(c,item,allowed,state=state)
            bgr=cv2.imdecode(np.frombuffer(image,np.uint8),cv2.IMREAD_COLOR)
            if bgr is None or bgr.shape[:2]!=(v['height'],v['width']):raise ValueError('inconsistent union')
            entry=_empty(source,shape,item['bounds'],job['frameSet'],job['window']['startAt'])
            entry.update(prior=key,pixels=bgr,stat=p['stats'],version=p['lastVersion'],prev=p['lastMember'])
            buckets[source,*shape]=entry
    return buckets,req['throughUs']

def _first(state,src,lo,hi,mode):
    # A missing early archive is common when asking for seven days on a new system.
    if mode=='sampled':
        import camera_history_index
        tail=max(lo,time.time()-ring.RETENTION)
        if tail<=lo:return lo
        stamp=next(camera_history_index.stamps(state,src,lo,min(hi,tail)),None)
        return min(tail,stamp[0])if stamp else tail
    from camera_replay import directory
    d=directory(state,src)
    if not d:return hi
    import re
    candidates=[int(m.group(1))*60 for p in d.glob('camera-*.idx') if
                 (m:=re.fullmatch(r'camera-(\d{10})-[0-9a-f]{32}\.idx',p.name)) and int(m.group(1))*60+60>lo]
    return max(lo,min(candidates,default=hi))

def execute(state,db,store,cams,allowed,a,b,known,args):
    if not cams:raise ValueError('choose an authorized camera')
    sw._scope(cams,allowed)
    mode=args.get('frameSet','sampled');region=args.get('region')
    if mode not in ('sampled','native'):raise ValueError('invalid camera frame set')
    if region is not None and not (isinstance(region,list) and len(region)==4 and all(
        type(v)in (int,float)and math.isfinite(v)for v in region)and 0<=region[0]<region[2]<=1 and 0<=region[1]<region[3]<=1):
        raise ValueError('invalid temporal crop')
    t0=time.monotonic()
    job=dict(sources=sorted(cams),window=dict(startAt=iso(a),endAt=iso(b)),endUs=round(b*1e6),frameSet=mode,region=region)
    cursor=round(a*1e6);buckets={}
    if args.get('unionCursor'):
        buckets,cursor=_open_previous(state,store,allowed,args['unionCursor'],job)
    horizon=time.time()-archive.retention(state,ring.RETENTION)
    first=max(cursor/1e6,horizon)
    if first<b:
        first=min(b,min(_first(state,s,first,b,mode)for s in cams))
    cursor=max(cursor,round(first*1e6))
    interval=2 if mode=='native'else 20
    while cursor<job['endUs']:
        until=min(job['endUs'],cursor+interval*1000000)
        for src in cams:
            for stamp,m,data in _range(state,src,cursor/1e6,until/1e6,mode):
                w,h=m['width'],m['height'];key=(src,w,h)
                if key not in buckets:
                    buckets[key]=_empty(src,(w,h),_box(region,w,h),mode,iso(a))
                _apply(buckets[key],m,data)
        cursor=until
        if time.monotonic()-t0>=MAX_WORK_SECONDS:break
    return _write(state,store,db,allowed,job,min(cursor,job['endUs']),buckets)


def member_page(state,item,offset,limit,allowed,at,known):
    # Earlier pages have their own clocks and independently authorized identity.
    stack=[];left=offset;current=item;total=item['frameCount'];seen=set()
    with sw.connection(state)as c:
        while current:
            if current['artifactId']in seen:raise ValueError('cyclic history')
            seen.add(current['artifactId']);payload=current['payload'];rows=payload['records']
            first=current['frameCount']-len(rows)
            if offset<current['frameCount']and offset+limit>first:
                stack.append(rows[max(0,offset-first):offset+limit-first])
            if offset>=first or not payload['previous']:break
            current=sw._artifact(c,payload['previous'],allowed,at,known)
            if current['kind']!='time-union' or current['source']!=item['source']:raise ValueError('incompatible history')
    selected=[r for group in reversed(stack)for r in group]
    out=dict(offset=offset,total=total,samples=selected)
    if offset+len(selected)<total:out['nextOffset']=offset+len(selected)
    return out
