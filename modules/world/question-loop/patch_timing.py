"""Temporal evidence at the same measured image region. No model inference or acquisition."""
import datetime,math,time,json
from collections import Counter
from pathlib import Path
import numpy as np
import cv2
import local_clip_broker as ring
import sensory_workspace as sw
from history_sensor import seconds,when
from sensor_archive import retention
cv2.setNumThreads(1)
METHOD='regional-shift-v1'
NOTE='Observed appearance in fixed image coordinates. Times bound the sampled change, not its exact onset. Lighting, occlusion, a moving subject or an unreported camera movement can cause a difference.'
def selection(state,example,allowed,known):
    item=sw.read_item(state,example,allowed_sources=allowed,known_at=known)
    if (item['kind']not in ('mask','box','image','appearance-region','visual-transition','region-pose-support')or
        not item.get('source')or not item.get('bounds')or not item.get('parentSize')):
        raise ValueError('select an original image or region')
    p=item['payload'];v=p.get('view')or{}
    if v.get('annotated')or(v.get('derivation')or{}).get('format')in ('overlay','graph','map'):
        raise ValueError('select original pixel coordinates')
    change=p.get('observation')or{}
    lens=v.get('lensContext')or{}
    signal=item.get('visualTransition')or{}
    if item['kind']=='region-pose-support':
        earlier=sw.read_item(state,item['derivedFrom'][0],allowed_sources=allowed,known_at=known)
        signal=earlier.get('visualTransition')or{}
    epoch=v.get('lensEpoch')or lens.get('epoch')or(signal.get('opticalEpoch')or{}).get('lens')
    reg=v.get('registrationGeneration')or lens.get('cameraRegistrationGeneration')or signal.get('registrationGeneration')
    x,y,r,b=item['bounds'];w,h=item['parentSize']
    if not epoch or not (0<=x<r<=w and 0<=y<b<=h):raise ValueError('missing view epoch or invalid coordinates')
    return dict(source=item['source'],artifactId=item['artifactId'],bounds=item['bounds'],parentSize=item['parentSize'],
                registrationGeneration=reg,lensEpoch=epoch)
def collect(state,area,start,end,known):
    # Work only on the downsampled decoded measurements. The replay uses actual original pixels.
    src=area['source'];w,h=area['parentSize'];l,t,r,b=area['bounds']
    nx=min(24,max(1,(r-l)//6));ny=min(24,max(1,(b-t)//6))
    groups=[];part=[];seen=set();reasons=Counter();cursor=max(start,time.time()-retention(state,ring.RETENTION))
    stop=min(end,known,time.time());gen=area.get('registrationGeneration')
    while cursor<stop:
        until=min(stop,cursor+12)
        for tm,m,raw in ring.samples(state,src,cursor,until,'video-frame'):
            if not start<=tm<stop or (tm,m['sha256']) in seen:continue
            seen.add((tm,m['sha256']))
            clock=m.get('captureClock')or{}
            epoch=(clock.get('transportEpoch'),clock.get('decoderEpoch'))
            registration=m.get('registrationGeneration')
            reason=None
            if m.get('source')!=src or [m['width'],m['height']]!=[w,h]:reason='incompatibleRaster'
            elif not all(epoch) or m.get('lensEpoch')!=area['lensEpoch']:reason='differentEpoch'
            elif gen and registration and registration!=gen:reason='differentRegistration'
            if reason:
                if part:groups.append(part);part=[]
                reasons[reason]+=1
                continue
            if part:
                prev=part[-1]
                if (tm<=prev['t'] or tm-prev['t']>1.5 or epoch!=prev['epoch'] or
                    (registration and prev['generation'] and registration!=prev['generation'])):
                    groups.append(part);part=[]
                    reasons['discontinuity']+=1
            if not gen and registration:gen=registration
            # Decode once, no writing or augmentation. Preserve exact parent coordinates.
            im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
            if im is None or im.shape[:2]!=(h,w):
                if part:groups.append(part);part=[]
                reasons['unreadable']+=1;continue
            grid=cv2.resize(im[t:b,l:r],(nx,ny),interpolation=cv2.INTER_AREA).reshape(-1,3).astype('f')
            outer=im[::24,::24].reshape(-1,3)
            # Outside support may be absent for full-frame queries.
            yy,xx=np.mgrid[0:h:24,0:w:24]
            outside=((xx<l)|(xx>=r)|(yy<t)|(yy>=b)).ravel()
            color=np.median(outer[outside],axis=0) if outside.any()else np.zeros(3,dtype='f')
            part.append(dict(t=tm,at=m['observedAt'],sha=m['sha256'],epoch=epoch,generation=registration,grid=grid,offset=color.astype('f')))
        cursor=until
    if part:groups.append(part)
    return groups,dict(inspected=len(seen),accepted=sum(map(len,groups)),continuousRuns=len(groups),
       withRegistration=sum(bool(s['generation'])for g in groups for s in g),exceptions=dict(reasons),
       grid=[nx,ny],outsideSamples=bool((r-l)*(b-t)<w*h))
def score_group(samples):
    if len(samples)<6:return []
    times=np.array([x['t']for x in samples])
    features=np.array([x['grid']for x in samples])
    shift=np.array([x['offset']for x in samples])
    adjusted=features-shift[:,None,:]
    result=[]
    def representative(a,b):
        values=adjusted[a:b];middle=np.median(values,axis=0)
        dev=np.abs(values-middle).mean(axis=(1,2))
        return a+int(np.argmin(dev)),float(np.median(dev))
    for i in range(3,len(samples)-2):
        # Never use future verification samples in candidate selection.
        first=int(np.searchsorted(times,times[i-1]-2))
        stop=int(np.searchsorted(times,times[i]+2,side='right'))
        if i-first<3 or stop-i<3:continue
        before,left=representative(first,i);after,right=representative(i,stop)
        difference=float(np.mean(np.abs(adjusted[before]-adjusted[after])))
        raw=float(np.mean(np.abs(features[before]-features[after])))
        step=float(np.mean(np.abs(features[i-1]-features[i])))
        rank=max(0.,difference-left-right)
        result.append(dict(first=first,last=stop-1,step=step,index=i,before=before,after=after,
                    score=rank,meanAbs=raw,compensated=difference,scatter=[left,right]))
    return result
def aggregate(group,scores):
    # Select distinct measured windows by nonmaximum suppression. No inference of continuous change.
    from bisect import bisect_left
    rows=[];selected=[]
    for x in sorted(scores,key=lambda r:-r['score']):
        if x['score']<=0:continue
        a=group[x['first']]['t'];b=group[x['last']]['t'];j=bisect_left(selected,(a,b))
        if (j and selected[j-1][1]>=a) or (j<len(selected)and selected[j][0]<=b):continue
        selected.insert(j,(a,b));rows.append(x)
    return rows
def original(p):return dict(observedAt=p['at'],parentSha256=p['sha'],registrationGeneration=p['generation'])

def inputs(state,args,allowed,cams,known,end):
    if args.get('exampleArtifactId'):
        if args.get('region')is not None:raise ValueError('choose an example or a direct region')
        chosen=selection(state,args['exampleArtifactId'],allowed,known)
        if chosen['source']not in cams:raise ValueError('camera outside selection')
        return chosen
    if len(cams)!=1 or not args.get('region'):raise ValueError('choose one camera and a normalized region')
    source=cams[0];sw._scope([source],allowed)
    r=args['region']
    if not (len(r)==4 and all(type(x)in (int,float)and math.isfinite(x)for x in r)
            and 0<=r[0]<r[2]<=1 and 0<=r[1]<r[3]<=1):raise ValueError('invalid area')
    # A region without a reference is specified in normalized coordinates.
    # Resolve it from the selected recorded view, never from today's camera.
    return dict(source=source,region=r)

def camera_area(state,choice,start,end):
    if 'parentSize' in choice:return choice
    import sensor_archive
    src=choice['source']
    last=max(start,end-ring.RETENTION)
    evidence=ring.samples(state,src,last,end,'video-frame')
    record=next((v for t,v,b in reversed(evidence)if t<end and v.get('lensEpoch')),None)
    if not record:
        for t,v in sensor_archive.metadata(state,src,start,end,'video-frame'):
            if v.get('lensEpoch'):record=v
    if not record:return None
    width,height=record['width'],record['height']
    bounds=[int((math.floor if i<2 else math.ceil)(n*(width if i%2==0 else height))) for i,n in enumerate(choice['region'])]
    return dict(source=src,parentSize=[width,height],bounds=bounds,lensEpoch=record['lensEpoch'],registrationGeneration=record.get('registrationGeneration'))

def report(group,candidate):
    first,idx,last=candidate['first'],candidate['index'],candidate['last']
    left,right=group[candidate['before']],group[candidate['after']]
    compared=[original(z) for z in group[first:last+1]]
    before,after=left['grid'],right['grid']
    # The best pair of stable windows need not meet at the actual appearance
    # transition. Locate the change separately using every original sample
    # between their two representative frames, in the same color coordinates.
    segment=group[candidate['before']:candidate['after']+1]
    corrected=np.array([v['grid']-v['offset'] for v in segment])
    d0=np.abs(corrected-corrected[0]).mean(axis=(1,2))
    d1=np.abs(corrected-corrected[-1]).mean(axis=(1,2))
    loss=d0.cumsum()[:-1]+d1[::-1].cumsum()[::-1][1:]
    best=int(np.argmin(loss))
    early,late=segment[best:best+2]
    evidence=dict(before=original(early),after=original(late),
         durationMs=round(1000*(late['t']-early['t']),3),
         adjacentColorDifference=round(float(np.abs(late['grid']-early['grid']).mean()),3),
         evidenceConsistent=bool(d0[best]<d1[best] and d1[best+1]<d0[best+1]),
         method='Minimum sum of absolute appearance errors between measured window representatives. A gradual or repeated change may have no unique boundary.')
    check=None
    for r in group[last+1:]:
        delay=r['t']-group[last]['t']
        if delay>4.5:break
        if delay<3:continue
        a=float(np.mean(np.abs(r['grid']-before)));b=float(np.mean(np.abs(r['grid']-after)))
        check=dict(**original(r),secondsFromWindowEnd=round(delay,6),differenceFromBefore=round(a,3),
                   differenceFromAfter=round(b,3),closerTo='before' if a<b else 'after' if b<a else 'equal')
        break
    return dict(score=round(candidate['score'],3),rawMeanDifference=round(candidate['meanAbs'],3),
        illuminationAdjustedDifference=round(candidate['compensated'],3),
        withinWindowVariation=[round(x,3)for x in candidate['scatter']],
        splitBetween=[early['at'],late['at']],boundary=evidence,before=original(left),after=original(right),
        later=check,observations=compared,originalCount=len(compared),
        registeredCount=sum(bool(p['registrationGeneration'])for p in compared))

def recorded_views(state,area,entry):
    src=area['source'];w,h=area['parentSize'];l,t,r,b=area['bounds']
    region=[(l+.25)/w,(t+.25)/h,(r-.25)/w,(b-.25)/h]
    views=[]
    for role,sample in [('before',entry['before']),('boundary-before',entry['boundary']['before']),
                        ('boundary-after',entry['boundary']['after']),('after',entry['after']),('check',entry['later'])]:
        if not sample:continue
        if views and views[-1]['observedAt']==sample['observedAt']:
            views[-1]['sampleRoles'].append(role)
            continue
        at=seconds(sample['observedAt'])
        options=[(m,raw)for tm,m,raw in ring.samples(state,src,at-.000001,at+.000001,'video-frame')
            if m['source']==src and m['observedAt']==sample['observedAt']and m['sha256']==sample['parentSha256']
            and m.get('lensEpoch')==area['lensEpoch'] and [m['width'],m['height']]==area['parentSize']]
        if len(options)!=1:return []
        m,raw=options[0]
        if m.get('registrationGeneration') and area.get('registrationGeneration') and m['registrationGeneration']!=area['registrationGeneration']:return []
        v,data=ring.image_region({k:x for k,x in m.items()if k!='historicalCalibration'},raw,region)
        if v['region']['pixelBounds']!=area['bounds']or ring.digest(data)!=v['sha256']:return []
        v['sampleRoles']=[role]
        views.append(v)
    return views
def store_entry(state,db,store,allowed,area,entry):
    src=area['source'];sw._scope([src],allowed)
    import media_reference as media
    left=entry['observations'][0]['observedAt']
    end=(entry['later']or entry['observations'][-1])['observedAt']
    interval=dict(startAt=left,endAt=end)
    values={k:v for k,v in entry.items()if k!='observations'}
    rid=sw._sha([METHOD,area,entry])
    req=sw.envelope('regional-appearance',rid,[src],end,interval=interval)
    parent=[area['artifactId']] if area.get('artifactId') else []
    with sw.connection(store,True)as c:
        obj=sw.add(c,req,'regional-appearance','patch',dict(area=area,details=entry),parents=parent,
               source=src,interval=interval,basis=NOTE,bounds=area['bounds'],parentSize=area['parentSize'],
               coordinateFrame='parent pixels XYXY, exclusive right and bottom',regionalChange=values)
        req['observations']=[sw.compact(obj)];req['evidenceIds']=obj['evidenceIds']
        sw.finish(c,req,NOTE)
    if db:sw._new_evidence(db,store,[obj],allowed)
    answer=dict(**values,source=src,senseRequestId=rid,artifactId=obj['artifactId'],evidenceIds=obj['evidenceIds'],
                bounds=area['bounds'],parentSize=area['parentSize'],interval=interval,imagesAvailable=False)
    answer['inspectFrames']=dict(kind='frame-step',artifactId=obj['artifactId'],sources=[src])
    views=recorded_views(state,area,entry)
    if not views:return answer
    times=[v['observedAt']for v in views]
    period=dict(startAt=times[0],endAt=times[-1])
    refid=sw._sha([METHOD,'sampled-views',obj['artifactId'],views])
    frames=sw.envelope('region-samples',refid,[src],times[-1],interval=period)
    try:
        with sw.connection(store,True)as c:
            records=[sw.image_artifact(c,frames,v,i,parents=[obj['artifactId']])for i,v in enumerate(views)]
            video=sw.add(c,frames,'video','images',dict(samples=times,phases=[v['sampleRoles']for v in views],changeArtifactId=obj['artifactId']),
                     source=src,parents=[i['artifactId']for i in records],interval=period,frameCount=len(times),
                     basis='Actual representative images at their measured times. No intervening frames implied.')
            frames['observations']=[sw.compact(video)];frames['evidenceIds']=video['evidenceIds']
            bound=media._plan(c,state,[video],allowed,None,None)
            _,images,_=bound.materialize()
            if len(images)!=len(views):raise ValueError('insufficient original media')
            sw.finish(c,frames,video['basis'])
        if db:sw._new_evidence(db,store,[video],allowed)
    except (media.MediaUnavailable,FileNotFoundError):return answer
    answer.update(imagesAvailable=True,original=dict(artifactId=video['artifactId'],format='original'),imageTimes=times,imageRoles=[v['sampleRoles']for v in views])
    return answer
def run(state,db,store,allowed,cams,start,end,known,args,base,offset,limit):
    import history_sensor as hist
    choice=inputs(state,args,allowed,cams,known,end)
    selection_start=max(start,known-retention(state,ring.RETENTION),end-300.)
    if selection_start>=end:return dict(base,status='unavailable',reason='No eligible retained time',result=[])
    area=camera_area(state,choice,selection_start,end)
    if selection_start>max(start,known-retention(state,ring.RETENTION)):
        from temporal_survey import survey
        survey_area=area or (choice if 'parentSize' in choice else None)
        if survey_area is not None:
            broad=survey(state,survey_area,start,end,known,args)
            if broad:base['survey']=broad
        older={k:v for k,v in args.items()if k in ('exampleArtifactId','sources','region','allPatches','limit')}
        older.update(kind='patch-history',knownAt=when(known),timeRange=dict(startAt=when(start),endAt=when(selection_start+10)))
        base['earlierWindow']=older
    if not area:return {**base,'status':'unavailable','reason':'No image support for the requested region.','result':[]}
    groups,coverage=collect(state,area,selection_start,end,known)
    scored=[]
    for group in groups:
        estimates=score_group(group)
        for z in aggregate(group,estimates):
            scored.append(report(group,z))
    scored.sort(key=lambda row:(row['score'],row['splitBetween'][1]),reverse=True)
    effective=[];omitted=0
    for row in scored:
        if row['score']<6 and not args.get('allPatches'):omitted+=1;continue
        effective.append(row)
    sig=sw._sha([area,[(r['before']['parentSha256'],r['after']['parentSha256'],(r.get('later')or{}).get('parentSha256'))for r in effective]])
    if args.get('sequenceSha256') and sig!=args['sequenceSha256']:return dict(base,status='unavailable',reason='Historical samples changed. Select the time window again.')
    base.update(area=area,coverage=coverage,meaning=NOTE,weakerCandidates=omitted,sequenceSha256=sig,
        ranking='Nonoverlapping comparisons by mean color change after illumination adjustment and local variation. allPatches includes weak positive differences. Earlier windows overlap for boundary support.')
    out=hist.page(effective,base,'patch-history',selection_start,end,known,offset,limit,args)
    if 'nextPage'in out:out['nextPage']['sequenceSha256']=sig
    out['result']=[store_entry(state,db,store,allowed,area,row)for row in out['result']]
    if not effective:out.update(reason='No change over the reporting threshold. Missing samples and occlusion remain unknown.')
    if not coverage['accepted']:out.update(status='unavailable',reason='No corresponding frames in this time window.')
    return out
