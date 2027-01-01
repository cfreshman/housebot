"""Measured alignment of existing image artifacts, pose rows and selected PCM.

A pair describes two image coordinates. Unobserved paths, identity, activity and sound origin are unknown.
No capture, audio decode, model requests, estimated point interpolations or external transfers.
"""
from collections import Counter,defaultdict,deque
from contextlib import closing
from datetime import datetime,timedelta,timezone
from fractions import Fraction
import json,math,sqlite3,hashlib
from pathlib import Path
from statistics import median
import sample_lineage as sl

BASIS='Same camera, transport, decoder, exact presentation time, receiver timestamp and decoded image digest. Distances are shifts between endpoints in torso lengths. A track can be wrong. Missing observations are unknown. Microphone indices are nominal, without evidence of common physical origin or exposure synchronization.'
def identity(v):
    def decode(clock):
        if not clock:return None
        keys=('transportEpoch','decoderEpoch','sourceTimebaseNumerator','sourceTimebaseDenominator')
        if not all(clock.get(k) for k in keys) or clock.get('sourcePts') is None:return None
        if not all(type(clock.get(k)) is int for k in (*keys[2:],'sourcePts')):return None
        a,b=(clock[k] for k in keys[2:])
        if a<=0 or b<=0:return None
        return clock[keys[0]],clock[keys[1]],Fraction(clock['sourcePts']*a,b)
    ids={p for p in (decode(v.get('captureClock')),decode(v.get('clock'))) if p}
    return next(iter(ids)) if len(ids)==1 else None

def registered(v,m):
    cam=m.get('camera_motion')or{}
    lens=v.get('lensContext')or{}
    witness=(v.get('decisionRayWitness')or{}).get('alignment')or{}
    generations={g for g in (v.get('registrationGeneration'),lens.get('cameraRegistrationGeneration'),witness.get('registrationGeneration')) if g}
    return (len(generations)==1 and cam.get('registrationGeneration') in generations and
            cam.get('status')=='stable' and not cam.get('needsRelocalization') and
            lens.get('cameraGeometryValid') is not False)

def centers(m):
    h,w=m.get('frame_height'),m.get('frame_width')
    if not (w and h):return {}
    keys=m.get('pose_track_ids') or []
    multiple=Counter(keys);out={}
    for track,pose in zip(keys,m.get('poses')or []):
        if track is None or multiple[track]!=1 or len(pose)<25:continue
        joints=[pose[i] for i in (11,12,23,24)]
        if not all(0<=p['x']<=1 and 0<=p['y']<=1 and min(p.get('visibility',0),p.get('presence',0))>=.65 for p in joints):continue
        xy=[(p['x']*w,p['y']*h) for p in joints]
        a,b=[((u[0]+v[0])/2,(u[1]+v[1])/2) for u,v in (xy[:2],xy[2:])]
        scale=math.dist(a,b)
        if scale>=12*w/1920:out[track]=((a[0]+b[0])/2,(a[1]+b[1])/2,scale)
    return out


def from_reference(state,reference,allowed,cameras=()):
    """Compare only selected observations. No image or audio decoding."""
    import sensory_workspace as ws
    ws._scope(cameras,allowed)
    group,items=ws._selected(state,reference,allowed)
    videos=[i for i in items if i['kind']=='video']
    if group is None and len(videos)==1:
        images=[ws.read_item(state,j,allowed_sources=allowed) for j in videos[0]['derivedFrom']]
        if any(x['kind']!='image' or x['source']!=videos[0]['source'] for x in images):
            raise ValueError('unavailable video members')
        items+=images
    inputs=[i for i in items if i['kind']in ('audio','image')]
    # On a purely visual selection camera names filter the recorded members.
    # They cannot supply additional exposures or imply a microphone request.
    # Preserve the existing cross-stream path for an actual selected clip.
    if cameras and not any(x['kind']=='audio' for x in inputs):
        names={i['source'] for i in inputs if i['kind']=='image'}
        if not set(cameras)<=names:raise ValueError('camera outside selected images')
        return from_observations(state,[i for i in inputs if i['source'] in cameras],allowed)
    return from_observations(state,inputs,allowed,cameras)

def from_observations(state,inputs,allowed,cameras=()):
    import sensory_workspace as ws
    ws._scope([s for i in inputs for s in i['sources']]+list(cameras),allowed)
    clips=[i for i in inputs if i['kind']=='audio']
    matches=analyze(state,inputs)
    traces=[]
    for part in matches:
        frames=part['frames']
        scope=[part['source']]
        if part.get('microphone'):scope.append(part['microphone']['source'])
        support=dict(sampledFrames=len(frames),exactPoseFrames=sum('poseObservationId'in f for f in frames),
                     torsoFrames=sum(f['pose']=='torsoProposal' for f in frames))
        if part.get('microphone'):
            support['framesInSelectedPCM']=sum(f.get('nominalMicIndex') is not None for f in frames)
            support['pairsInSelectedPCM']=sum('nominalMicIndices'in p for p in part['pairs'])
        traces.append(dict(scope=scope,mode='selected-frames',data=part,counts=support))
    if len({part['source']for part in matches})>1:
        from cross_view_pose import comparisons
        traces.extend(comparisons(state,matches))
    if cameras:
        if not clips:raise ValueError('a selected microphone interval is required for separate camera histories')
        with closing(sqlite3.connect((Path(state)/'observations.sqlite').resolve().as_uri()+'?mode=ro',uri=True,timeout=1))as db:
            db.execute('pragma query_only=on');db.execute('begin')
            for item in clips:
                ac=item['payload']['coverage']
                sound=sl.recorded(ac)
                if not sound:raise ValueError('selected sample lineage unavailable')
                for src in dict.fromkeys(cameras):
                    if ac['source']==src:raise ValueError('select a camera for the second stream')
                    p=stream(db,src,sound.origin_ns,sound.boundary_ns(sound.count),sound)
                    p.update(parents=[item['artifactId']],microphone=dict(source=ac['source'],artifactId=item['artifactId'],
                             rate=ac['sampleRate'],sampleCount=sound.count,delivered=[sound.observed_start,sound.observed_end],
                             cadenceOnlyJoins=sound.cadence_only,digest=sound.wav_sha))
                    traces.append(dict(scope=[src,ac['source']],mode='independent-camera-stream',data=p,
                                  counts=dict(poseRecords=len(p['measurements']),torsoFrames=sum(o['torsoProposals']>0 for o in p['measurements']))))
    ws._scope([s for t in traces for s in t['scope']],allowed)
    return traces

INDEPENDENT='Separate camera observations during the selected microphone samples, matched only by nominal receiver time. These are not necessarily video frames. No source of sound, identity, activity or path between measurements established.'
def description(t):
    if t['mode']=='cross-view-geometry':
        from cross_view_pose import describe
        return describe(t)
    d=t['data'];pairs=d['pairs']
    info=dict(mode=t['mode'],**t['counts'],pairs=len(pairs),breaks=d['summary'].get('cadenceBreak',0))
    if 'deliveryTiming' in d:info['deliveryTiming']=d['deliveryTiming']
    if 'packetTiming' in d:info['packetTiming']=d['packetTiming']
    if pairs:
        # Largest measured endpoint shift is a cue. No claim of activity, identity or cause.
        top=max(pairs,key=lambda k:k['centerDeltaTorso'])
        info['largestShift']={k:top[k] for k in ('poseObsIds','sourceDeltaMs','arrivalDeltaMs','centerDeltaTorso','nominalMicIndices') if k in top}
    return info

def save(state,db,traces,allowed):
    import sensory_workspace as ws
    if not traces:return dict(status='unavailable',code='no-supported-timeline-input',newObservation=False)
    scopes=list(dict.fromkeys(s for t in traces for s in t['scope']))
    ws._scope(scopes,allowed)
    def bounds(t):
        m=t['data'].get('microphone')or{}
        raw=[f['observedAt'] for f in t['data'].get('frames',[])] + m.get('delivered',[])
        return dict(startAt=min(raw,key=sl.us),endAt=max(raw,key=sl.us))
    times=[bounds(t)for t in traces]
    span=dict(startAt=min((t['startAt']for t in times),key=sl.us),endAt=max((t['endAt']for t in times),key=sl.us))
    rid=ws._sha(['frame-timeline-v1',traces])
    req=ws.envelope('sense_timeline',rid,scopes,span['endAt'],interval=span)
    produced=[]
    with ws.connection(state,True)as c:
        for j,(trace,when) in enumerate(zip(traces,times)):
            d=trace['data']
            if trace['mode']=='cross-view-geometry':
                from cross_view_pose import BASIS as explanation
            else:explanation=BASIS if trace['mode']=='selected-frames' else INDEPENDENT
            item=ws.add(c,req,'timeline',j,dict(timeline=trace),parents=d['parents'],sources=trace['scope'],
                        interval=when,observed_at=when['endAt'],timelineSummary=description(trace),camera=d['source'],
                        basis=explanation)
            produced.append(item)
            req['observations'].append(ws.compact(item))
            req['evidenceIds'].extend(item['evidenceIds'])
        result=ws.finish(c,req,'Camera coordinates use the full parent image. A displacement compares two measured local track endpoints. A missing track does not establish absence.')
    ws._new_evidence(db,state,produced,allowed)
    response={**result,'newObservation':False}
    try:
        from timeline_access import present
        return present(response,produced)
    except ImportError:return response

def run(state,db,args,allowed):
    import sensory_workspace as ws
    if set(args)-{'operation','artifactId','senseRequestId','cameras'}:raise ValueError('unsupported timeline inputs')
    cameras=args.get('cameras',[])
    if not isinstance(cameras,list)or any(not isinstance(x,str)or not x for x in cameras):raise ValueError('invalid camera list')
    ref={k:args[k]for k in ('artifactId','senseRequestId') if k in args}
    return save(state,db,from_reference(state,ref,allowed,cameras),allowed)

def iso(us):
    return (datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(microseconds=us)).isoformat(timespec='microseconds')
def view_sha(v):
    return v.get('parentSha256') or (v.get('sha256') if not v.get('region') else None)

def measure(db,src,items,sound=None):
    """No joins on nearest arrival. Reads exact selected frames, plus preceding intervals for source cadence."""
    refs=defaultdict(list);frames=[];pairs=[];stats=Counter()
    for item in items:
        v=item['payload']['view'];t=sl.us(v['observedAt']);sig=identity(v)
        if src!=v['source'] or src!=item['source']:raise ValueError('invalid frame source')
        if v.get('derivation') or not view_sha(v):sig=None
        k=(t,sig,view_sha(v))
        refs[k].append(item)
    if not refs:return None
    selected=sorted(refs,key=lambda k:k[0])
    # Fetch actual matching rows and, for each time, the last 13 available same-source
    # predecessors. Independent of interval length or nominal camera frame rate.
    lookup={};parents=[]
    for t in sorted({k[0] for k in selected}):
        # Keep all rows at the requested receiver instant, including timestamp ties.
        for cond,limit in (('>=',''),('<','limit 13')):
            lower=iso(t-1) if cond=='>=' else iso(t)
            constraint='observed_at>=? and observed_at<?' if cond=='>=' else 'observed_at<?'
            args=(src,lower,iso(t+1)) if cond=='>=' else (src,lower)
            rows=db.execute("select id,observed_at,payload from observations where kind='pose' and source=? and "+constraint+" order by observed_at desc,id desc "+limit,args)
            for oid,when,raw in rows:
                if oid not in lookup:lookup[oid]=(sl.us(when),oid,json.loads(raw))
    rows=sorted(lookup.values());by=defaultdict(list)
    for j,(tm,oid,m) in enumerate(rows):by[(tm,identity(m))].append(j)
    exact={}
    for key in selected:
        t,sig,d=key
        hits=refs[key];v=hits[0]['payload']['view']
        ids=[a['artifactId']for a in hits];parents.extend(ids)
        rec=dict(imageIds=ids,observedAt=v['observedAt'],parentSha256=d,pose='unknown')
        frames.append(rec)
        if sound is not None:
            ns=sound.boundary_ns(1)-sound.origin_ns
            delta=t*1000-sound.origin_ns
            rec['nominalMicIndex']=delta//ns if 0<=delta<sound.count*ns else None
        candidates=by[(t,sig)]
        if not sig or not d or len(candidates)!=1:continue
        j=candidates[0];tm,oid,m=rows[j]
        if m.get('brokerFrameSha256')!=d:continue
        points=centers(m);ok=all(registered(a['payload']['view'],m) for a in hits)
        rec.update(poseObservationId=oid,registrationMatched=ok,
                   pose='torsoProposal' if points else 'weakProposal' if m.get('poses') else 'noProposal')
        if ok and points:exact[j]=(rec,points)
    for rec in frames:stats[rec['pose']]+=1
    pairs=displacements(rows,exact,stats,sound)
    from video_clocks import delivery,delivery_steps
    clocks=[refs[k][0]['payload']['view'] if k[1] else {'observedAt':refs[k][0]['observedAt']} for k in selected]
    # Carry the complete comparison on the trace, keeping the referenced views unchanged.
    return dict(source=src,summary=dict(stats),frames=frames,pairs=pairs,parents=parents,
                deliveryTiming=delivery(clocks),deliverySteps=list(delivery_steps(clocks)))

def displacements(rows,exact,stats,sound):
    pairs=[]
    for j in sorted(exact):
        if j-1 not in exact:continue
        past,left=exact[j-1];current,right=exact[j]
        ta,oa,a=rows[j-1];tb,ob,b=rows[j]
        w,h=b['frame_width'],b['frame_height']
        if (w,h)!=(a['frame_width'],a['frame_height']):stats['geometryChange']+=1;continue
        def epoch(x):
            key=identity(x)
            return (*key[:2],(x.get('camera_motion')or{}).get('registrationGeneration')) if key else None
        if epoch(a)!=epoch(b):stats['clockOrPoseChange']+=1;continue
        intervals=[]
        for pos in range(j-1,max(0,j-13),-1):
            t1,_,before=rows[pos-1];t2,_,after=rows[pos]
            if t2<=t1 or epoch(before)!=epoch(b) or epoch(after)!=epoch(b):break
            if identity(after)[2]<=identity(before)[2]:break
            intervals.append((t2-t1)/1e6)
        gap=max(.5,min(1.6,1.6*median(intervals))) if len(intervals)>=3 else .5
        dp=float(identity(b)[2]-identity(a)[2]);dt=(tb-ta)/1e6
        if min(dp,dt)<=0 or max(dp,dt)>gap:stats['cadenceBreak']+=1;continue
        keys=set(left)&set(right)
        if not keys:stats['trackUnlinked']+=1
        for track in sorted(keys,key=str):
            i,k=left[track],right[track];dist=2*math.dist(i[:2],k[:2])/(i[2]+k[2])
            p=dict(poseObsIds=[oa,ob],localTrack=track,arrivalDeltaMs=round(dt*1000,3),sourceDeltaMs=round(dp*1000,3),
                   centerDeltaTorso=round(dist,5),parentCentersUV=[[round(x/w,6),round(y/h,6)]for x,y,_ in [i,k]],
                   allowedCadenceMs=round(gap*1000,3))
            if sound is not None:
                span=[past['nominalMicIndex'],current['nominalMicIndex']]
                if None not in span:p['nominalMicIndices']=span
            pairs.append(p)
    return pairs

def stream(db,src,start_ns,end_ns,sound=None):
    """Independent, timestamped pose stream. Never use overlapping rows as frame substitutes."""
    lower=iso(start_ns//1000-1)
    upper=iso(end_ns//1000+1)
    columns="select id,observed_at,payload from observations where kind='pose' and source=? and "
    before=list(db.execute(columns+"observed_at<? order by observed_at desc,id desc limit 13",(src,lower)))
    active=db.execute(columns+"observed_at>=? and observed_at<? order by observed_at,id",(src,lower,upper))
    rows=[(sl.us(t),i,json.loads(s))for i,t,s in reversed(before)]
    stats=Counter();observations=[];exact={}
    for oid,t,raw in active:
        tm=sl.us(t);m=json.loads(raw);j=len(rows);rows.append((tm,oid,m))
        if not start_ns<=tm*1000<end_ns:continue
        stamp=identity(m);cam=m.get('camera_motion')or{}
        generation=cam.get('registrationGeneration')
        valid=bool(stamp and generation and cam.get('status')=='stable' and not cam.get('needsRelocalization'))
        points=centers(m)
        rec=dict(poseObservationId=oid,observedAt=t,payloadSha256=hashlib.sha256(raw.encode() if isinstance(raw,str) else raw).hexdigest(),
                 parentSha256=m.get('brokerFrameSha256'),registration=generation,stableTimingAndView=valid,
                 torsoProposals=len(points),poseProposals=len(m.get('poses')or[]))
        if sound is not None:rec['nominalMicIndex']=(tm*1000-sound.origin_ns)//(sound.boundary_ns(1)-sound.origin_ns)
        if valid and points:exact[j]=(rec,points)
        observations.append(rec)
    pairs=displacements(rows,exact,stats,sound)
    return dict(source=src,measurements=observations,pairs=pairs,summary=dict(stats))

def analyze(state,items):
    groups=defaultdict(list);clips={}
    for item in items:
        if item['kind']=='image':groups[item['source']].append(item)
        if item['kind']=='audio':clips[item['artifactId']]=item
    if not groups:return []
    dbfile=Path(state)/'observations.sqlite'
    out=[]
    with closing(sqlite3.connect(dbfile.resolve().as_uri()+'?mode=ro',uri=True,timeout=1))as db:
        db.execute('pragma query_only=on');db.execute('begin')
        for source,images in groups.items():
            for key,clip in (clips.items() if clips else [(None,None)]):
                ac=clip['payload']['coverage'] if clip else None
                sound=sl.recorded(ac) if ac else None
                trace=measure(db,source,images,sound)
                if not trace:continue
                if key:
                    trace['parents'].append(key)
                    trace['microphone']=dict(artifactId=key,source=clip['source'],support='selected-run' if sound else 'unavailable')
                    if sound:
                        from packet_timeline import add
                        add(state,source,images,trace,sound)
                        trace['microphone'].update(delivered=[sound.observed_start,sound.observed_end],
                            sampleCount=sound.count,rate=ac['sampleRate'],digest=sound.wav_sha,cadenceOnlyJoins=sound.cadence_only)
                out.append(trace)
    return out
