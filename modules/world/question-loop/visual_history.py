"""Query the rolling, nonsemantic image-change index. No sensor activation."""
from pathlib import Path
from contextlib import closing
import json,math,time,sqlite3
import history_sensor as hist
import sensory_workspace as sw
from visual_events import key
from visual_stream import stamp
from local_clip_broker import RETENTION,AUDIO_RETENTION
def location(state):return Path(state)/'sensory-cues/visual-transitions'
NOTE='Appearance in camera coordinates only. A changed patch can be caused by occlusion, a display, lighting or camera movement. Each result has a later supporting observation. No identity, cause, continuous path or world location is established.'
PHASE={'continued':'Different from the early window in both later windows.',
       'returned':'Different in the middle window and then closer to the earlier appearance.',
       'recent':'New difference in the third window with a later similar look.'}
def recent_counts(state,names,begin,end,known):
    path=location(state)/'observed.sqlite'
    if not path.exists():return {}
    totals={}
    with closing(hist.ro(path))as db:
        for name in names:
            value=db.execute('SELECT count(*) FROM differences WHERE source=? AND at>=? AND at<? AND reported<=?',(name,begin,end,known)).fetchone()[0]
            if value:totals[name]=value
    return totals
def overlap(box,dims,region):
    w,h=dims;x,y,r,b=box;l,t,u,v=region
    return (max(0,min(r,u*w)-max(x,l*w))*max(0,min(b,v*h)-max(y,t*h)))/max(1,(r-x)*(b-y))
def info(row):
    data=json.loads(row['note']);ident=data.pop('id')
    if (key(data)!=ident or row['id']!=ident or row['source']!=data['source'] or
            row['at']!=stamp(data['laterCheckedAt']) or row['started']!=stamp(data['startAt'])):
        raise ValueError('measured coverage mismatch')
    return {**data,'id':ident}
def save(store,db,allowed,event,report_at):
    src=event['source'];sw._scope([src],allowed)
    first=event['startAt'];last=event['laterCheckedAt']
    bounds=event['bounds'];rid=sw._sha(['visual-history-1',event['id']])
    summary=dict(meaning=PHASE[event['measured']['status']],measured=event['measured'],
            earlierAt=first,changeCandidateAt=event['changeCandidateAt'],laterCheckedAt=last,
            samples=len(event['samples']),observedRegistrationSamples=sum(bool(s['registrationGeneration'])for s in event['samples']),
            firstIndexedAt=hist.when(report_at),registrationGeneration=event['registrationGeneration'],opticalEpoch=event['opticalEpoch'])
    if event.get('analysisOrigin'):
        summary['analysisOrigin']=event['analysisOrigin']
        summary.pop('firstIndexedAt')
    iv=dict(startAt=first,endAt=last)
    req=sw.envelope('visual-transition',rid,[src],last,interval=iv)
    with sw.connection(store,True)as c:
        item=sw.add(c,req,'visual-transition','patch',dict(observation=event),source=src,
               interval=iv,bounds=bounds,parentSize=event['parentSize'],coordinateFrame='parent image XYXY, exclusive right and bottom',basis=NOTE,visualTransition=summary)
        req['observations']=[sw.compact(item)]
        req['evidenceIds']=item['evidenceIds']
        sw.finish(c,req,NOTE)
    if db:sw._new_evidence(db,store,[item],allowed)
    if event.get('analysisOrigin'):summary['firstCalculatedAt']=item['recordedAt']
    return dict(**summary,source=src,bounds=bounds,parentSize=event['parentSize'],interval=iv,artifactId=item['artifactId'],
                evidenceIds=item['evidenceIds'],senseRequestId=rid)
def execute(state,db,store,allowed,cams,start,end,known,args,base,offset,limit,root=None):
    folder=Path(root)if root else location(state)
    file=folder/'observed.sqlite'
    from archive_visual import plan,snapshot
    sw._scope(cams,allowed)
    region=args.get('region')
    if region is not None and (len(cams)!=1 or not isinstance(region,list)or len(region)!=4 or
         any(type(u)not in (int,float) or not math.isfinite(u)or u<0 or u>1 for u in region)
         or not (region[0]<region[2] and region[1]<region[3])):
        raise ValueError('choose one camera and a normalized image region')
    from view_grouping import candidates,distinct,evidence
    measured=[];coverage=[];details={}
    choice=plan(state,file,cams,start,end,known,args,allowed)
    if choice is None:return dict(base,status='unavailable',reason='Neither numerical observations nor retained images cover this time.',result=[])
    retro=choice['retrospective']
    if choice['next']:base['earlierWindow']=choice['next']
    if choice['start']>start:
        base['requestedWindow']=dict(startAt=hist.when(start),endAt=hist.when(end))
        start=choice['start']
    if retro:
        source,measurements=snapshot(state,cams,start,end,allowed)
        base.update(retrospective=True,calculatedAt=hist.when(time.time()),calculation=measurements,
            timingNote='Computed now from retained samples. The time filter is the later confirming exposure. These were not necessarily reported by the original observer.')
    else:source=hist.ro(file)
    with closing(source)as c:
        for name in cams:
            start0=start if retro else max(start,time.time()-AUDIO_RETENTION)
            instants=[x[0]for x in c.execute('select at from observations where source=? and at>=? and at<? order by at',(name,start0,end))]
            rows=candidates(c,name,start0,end,time.time() if retro else known,start-26 if retro else time.time()-AUDIO_RETENTION)
            before=len(measured)
            for row in rows:
                values=dict(row);values['box']=json.loads(values.pop('bounds'))
                details[row['id']]=values
                score=row['score'];fraction=None
                if region is not None:
                    fraction=overlap(values['box'],[values['width'],values['height']],region)
                    if fraction<=0:continue
                    score*=fraction
                measured.append((score,row['at'],row['id'],fraction))
            coverage.append(dict(source=name,checks=len(measured)-before,**hist.summary_of_instants(instants,start,end)))
        measured.sort(reverse=True)
        signature=sw._sha([v[2]for v in measured])
        base['patchCount']=len(measured)
        groups={};selection={}
        if not args.get('allPatches',False):
            measured,groups=distinct(measured,details)
            base['grouping']='Strongest overlapping observations per view. Use allPatches for every measurement.'
            if region is None and measured:
                from coverage_attention import spread
                signature=sw._sha(['coverage-survey-v1',signature])
                measured,selection=spread(measured,details,offset+limit)
                base['grouping']='One representative per overlapping group. Start with the strongest change, then discount repeatedly selected image areas. This is image coverage only. Use allPatches for every measurement in strength order, or region for a focused comparison.'
        if args.get('sequenceSha256')and signature!=args['sequenceSha256']:
            return dict(base,status='unavailable',reason='Selection changed during the rolling window. Start a new selection.')
        from sensor_archive import retention
        base.update(meaning=NOTE,coverage=coverage,sequenceSha256=signature,
                    bodyEvidence='Counts in the enclosing rectangle for one usable pose observation per phase. A null is unknown. Zero means no measured points inside on that sample, not absence. Set membership never identifies an occluder.',
                    timeFilter='Later confirmation time. Earlier supporting frames can precede the interval.',
                    numericRetentionSeconds=AUDIO_RETENTION,originalFrameRetentionSeconds=retention(state,RETENTION),liveFrameBufferSeconds=RETENTION)
        answer=hist.page(measured,base,'visual-changes',start,end,known,offset,limit,args)
        if 'nextPage'in answer:answer['nextPage']['sequenceSha256']=signature
        import phase_replay
        output=[];slot_cache={}
        for score,_,identifier,fraction in answer['result']:
            row=c.execute('select * from differences where id=?',(identifier,)).fetchone()
            event=info(row)
            detail=save(store,db,allowed,event,row['reported'])
            try:
                from pose_regions import link
                detail['bodyOverlap']=link(state,store,db,allowed,event,detail)
            except (OSError,ValueError,KeyError,TypeError,IndexError,ArithmeticError,ImportError,sqlite3.Error):
                detail['bodyOverlap']={'status':'unavailable'}
            detail['rankScore']=round(float(score),2)
            if identifier in selection:detail['survey']=selection[identifier]
            if identifier in groups:detail['group']=evidence(groups[identifier],details)
            if fraction is not None:detail['boxOverlapFraction']=round(fraction,4)
            src=event['source'];w,h=event['parentSize']
            detail['region']=[round(x/(w if i%2==0 else h),6) for i,x in enumerate(event['bounds'])]
            # The original supporting instants remain available as hashes, even when frames have expired.
            if time.time()-row['at']<RETENTION:
                detail['inspectInterval']=dict(kind='samples',sources=[src],timeRange=dict(startAt=event['startAt'],endAt=hist.when(row['at']+.000001)))
                detail['checkedFrameMayExpireAt']=hist.when(row['at']+RETENTION)
            try:
                detail['phaseReplay']=phase_replay.resolve(state,store,db,event,detail,allowed,slot_cache,through=min(known,end))
            except (OSError,ValueError,KeyError,TypeError,IndexError,ArithmeticError,sqlite3.Error):
                detail['phaseReplay']=dict(status='unavailable',reason='The exact phase pixels could not be verified.')
            playback=detail['phaseReplay']
            if playback.get('describeArgs'):
                detail['inspectInterval']=dict(kind='samples',sources=[src],timeRange=dict(startAt=event['startAt'],endAt=hist.when(row['at']+.000001)))
                if playback['periods']['check'].get('expiresAt'):
                    detail['checkedFrameMayExpireAt']=playback['periods']['check']['expiresAt']
            output.append(detail)
        phase_replay.expire_stale(output)
        if any('laterLooks'in row for row in output):
            answer['laterMeaning']='Separate recorded looks near 15, 45 and 120 seconds after each check, where the query extends that far. A fraction compares the same cells to two appearances. No continuous visibility or permanent state implied.'
        answer['result']=output
        return answer
