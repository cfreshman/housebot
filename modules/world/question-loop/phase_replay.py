"""Bind a measured change directly to the original short-lived image sequence."""
import math,time,sqlite3
import local_clip_broker as ring
import sensory_workspace as sw
import media_reference as media
from history_sensor import seconds,when
PHASES=('early','middle','recent','check')
def available(state,src,allowed,cache,event,retention):
    sw._scope([src],allowed)
    from sensor_archive import archived
    epoch=time.time()
    left=seconds(event['startAt'])-.000001
    right=seconds(event['laterCheckedAt'])+.000001
    # Bound memory to a single comparison plus the existing short live horizon,
    # even if an independent history policy covers several days.
    if src not in cache:
        cache[src]={(m['observedAt'],m['sha256']):(m,b,t+ring.RETENTION,'buffer') for t,m,b in
                    ring.live_samples(state,src,epoch-ring.RETENTION,epoch,'video-frame')
                    if m.get('source')==src and m.get('mediaType')=='video-frame'}
    rows=dict(cache[src])
    if retention>ring.RETENTION:
        for t,m,b in archived(state,src,left,right,'video-frame'):
            if m.get('source')==src and m.get('mediaType')=='video-frame' and ring.digest(b)==m.get('sha256'):
                rows[m['observedAt'],m['sha256']]=(m,b,t+retention,'archive')
    return rows

def resolve(state,store,db,event,detail,allowed,cache,*,through=None):
    src=event['source']
    sw._scope([src],allowed)
    counts=event['samplesByPeriod']+[1]
    if len(counts)!=4 or sum(counts)!=len(event['samples']):raise ValueError('incomplete measurement layout')
    current=time.time()
    from sensor_archive import retention
    lifetime=retention(state,ring.RETENTION)
    raw=available(state,src,allowed,cache,event,lifetime) if current-seconds(event['laterCheckedAt'])<lifetime else {}
    originals=raw
    window=event['opticalEpoch'];periods={};selected=[];index=0
    for phase,n in zip(PHASES,counts):
        members=event['samples'][index:index+n];index+=n
        good=[]
        for record in members:
            obs=record['observedAt']
            slot=raw.get((obs,record['parentSha256']))
            if not slot or not seconds(obs)<=current<slot[2]:continue
            m,b,expiry,storage=slot;clock=m.get('captureClock') or {}
            if (m.get('lensEpoch')!=window['lens'] or clock.get('transportEpoch')!=window['transport']
                    or clock.get('decoderEpoch')!=window['decoder'] or [m['width'],m['height']]!=event['parentSize']):continue
            gen=m.get('registrationGeneration')
            if gen and event.get('registrationGeneration') and gen!=event['registrationGeneration']:continue
            if not gen and record.get('registrationGeneration'):continue
            good.append((m,b,expiry,storage))
        periods[phase]=dict(measured=n,available=len(good))
        if good:
            # Most recent actual instant in each window maximizes the lifetime of this particular set.
            m,b,expiry,storage=max(good,key=lambda x:x[2]);selected.append((phase,m,b,expiry))
            periods[phase].update(selectedAt=m['observedAt'],storage=storage,expiresAt=when(expiry))
    result=dict(status='unavailable',checkedAt=when(current),periods=periods,
           missingPeriods=[k for k,v in periods.items()if not v['available']],
           liveBufferFirstFrameExpiry=when(seconds(event['startAt'])+ring.RETENTION),
           note='One original crop per available phase in chronological order. Gaps are sample spacing, not proof of inactivity. Playback requires the same retained bytes.')
    if len(selected)<2:
        result['reason']='No verified phase pixels remain.' if not selected else 'Only one phase remains.'
        return result
    l,t,r,b=event['bounds'];w,h=event['parentSize']
    # The source cropper uses floor for the top/left and ceil for right/bottom.
    # Address an interior subpixel on either side to get exact integer bounds.
    box=[(l+.25)/w,(t+.25)/h,(r-.25)/w,(b-.25)/h]
    views=[]
    for phase,m,pixels,expires in selected:
        base={k:v for k,v in m.items()if k!='historicalCalibration'}
        crop,raw=ring.image_region(base,pixels,box)
        if (crop.get('parentSha256')!=m['sha256'] or ring.digest(raw)!=crop['sha256']
            or crop['region']['pixelBounds']!=event['bounds']):raise ValueError('source region mismatch')
        views.append(crop)
    times=[v['observedAt'] for v in views]
    expiry=min(s[3]for s in selected)
    result['expiresAt']=when(expiry)
    result['gaps']=[dict(fromAt=a,toAt=b,seconds=round(seconds(b)-seconds(a),6))for a,b in zip(times,times[1:])]
    if time.time()>=expiry:
        result['reason']='The original selection expired during verification.'
        return result
    interval={'startAt':times[0],'endAt':times[-1]}
    rid=sw._sha(['observed-phase-clip-v1',detail['artifactId'],views])
    req=sw.envelope('visual-phase-samples',rid,[src],times[-1],interval=interval)
    try:
        with sw.connection(store,True)as c:
            earlier=sw._artifact(c,detail['artifactId'],allowed)
            if earlier['kind']!='visual-transition' or earlier['payload']['observation']['id']!=event['id']:
                raise ValueError('change binding mismatch')
            frames=[sw.image_artifact(c,req,v,i,parents=[detail['artifactId']])for i,v in enumerate(views)]
            video=sw.add(c,req,'video','phases',dict(samples=times,phases=[s[0]for s in selected],
                       changeArtifactId=detail['artifactId']),source=src,interval=interval,
                       parents=[f['artifactId']for f in frames],frameCount=len(views),basis=result['note'])
            req['observations']=[sw.compact(video)]
            req['evidenceIds']=video['evidenceIds']
            req['phases']=[s[0]for s in selected]
            link=media._plan(c,state,[video],allowed,None,None)
            result['expiresAt']=when(min(expiry,link.expiry_us/1e6))
            _,images,_=link.materialize()
            if len(images)!=len(views):raise ValueError('selection lost media')
            sw.finish(c,req,result['note'])
        if db:sw._new_evidence(db,store,[video],allowed)
    except (media.MediaUnavailable,FileNotFoundError):
        result.update(reason='Underlying originals changed before verification.')
        return result
    result.update(status='complete' if len(selected)==4 else 'partial',
        selectedCount=len(views),senseRequestId=rid,artifactId=video['artifactId'],evidenceIds=video['evidenceIds'],
        describeArgs=dict(references=[dict(artifactId=video['artifactId'],format='original')]))
    if through is not None and through>=seconds(event['laterCheckedAt'])+15:
        try:
            import later_patch
            more=later_patch.inspect(state,store,db,event,detail,allowed,originals,through)
            if more:detail['laterLooks']=more
        except (OSError,TypeError,ValueError,KeyError,IndexError,ImportError,ArithmeticError,sqlite3.Error):
            detail['laterLooks']=dict(status='unavailable',reason='No verified later measurements.')
    return result

def expire_stale(rows):
    now=time.time()
    for row in rows:
        check=row.get('phaseReplay')or{}
        if 'describeArgs' in check and seconds(check['expiresAt'])<=now:
            check.pop('describeArgs');check.update(status='unavailable',reason='The selected media expired before delivery.')
