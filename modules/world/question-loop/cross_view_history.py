"""Find comparable shoulder and hip observations without replaying entire movies."""
from bisect import bisect_left
from collections import defaultdict,Counter
from contextlib import closing
from itertools import combinations
from pathlib import Path
import json,sqlite3,time

import camera_history_index as index
import cross_view_pose as geometry
import frame_timeline as timeline
import history_sensor as hist
import local_clip_broker as ring
import sample_lineage as sl
import sensor_archive as archive
import sensory_workspace as sw

PAGE=120.
NOTE=('Actual samples selected on the receiver clock. Paired views are alternative geometry '
      'hypotheses, not synchronized exposures, identities, activity labels or occupancy counts. '
      'One low-error comparison per clip interval is listed first. Other candidates are pageable. '
      'A missing pose, archive or camera registration can leave a period without comparisons.')

def _pairs(state,cams,start,begin,end):
    # Page ownership follows the later observation. Neighbors on both sides
    # of a boundary are considered, without assigning a pair to both pages.
    rows={};candidates=[];seen=Counter()
    for src in cams:
        rows[src]=[round(t*1e6) for t,_ in index.stamps(state,src,start,end)]
        seen[src]=len(rows[src])
    for left,right in combinations(cams,2):
        a,b=rows[left],rows[right]
        for i,t in enumerate(a):
            j=geometry._nearest(b,t)
            if j is None or geometry._nearest(a,b[j])!=i:continue
            u=b[j]
            if max(t,u)<round(begin*1e6):continue
            candidates.append(((left,t),(right,u)))
    return candidates,dict(seen)

def _eligible(state,candidates,begin,end):
    keys={key for pair in candidates for key in pair}
    if not keys:return {}
    eligible={};duplicate=set()
    file=Path(state)/'observations.sqlite'
    if not file.is_file():return {}
    with closing(hist.ro(file))as c:
        for src in sorted({src for src,t in keys}):
            sql="SELECT id,observed_at,payload FROM observations WHERE source=? AND kind='pose' AND observed_at>=? AND observed_at<? ORDER BY observed_at,id"
            for oid,tm,data in c.execute(sql,(src,hist.when(begin-.000001),hist.when(end+.000001))):
                ident=(src,sl.us(tm))
                if ident not in keys:continue
                try:
                    pose=json.loads(data)
                    if not timeline.centers(pose):continue
                    frame=dict(observedAt=tm,parentSha256=pose['brokerFrameSha256'],poseObservationId=oid,imageIds=[])
                    if ident in eligible:duplicate.add(ident)
                    eligible[ident]=frame
                except (TypeError,IndexError,KeyError,ValueError):continue
        complete={key for pair in candidates if all(k in eligible and k not in duplicate for k in pair)for key in pair}
        results={}
        for key in sorted(complete):
            try:sample=geometry._snapshot(c,state,key[0],eligible[key])
            except (TypeError,IndexError,KeyError,ValueError,OverflowError,OSError):continue
            if sample:results[key]=sample
        return results

def _rank(candidates,results):
    choices=[]
    for first,second in candidates:
        if first not in results or second not in results:continue
        t,f,one=results[first];u,g,two=results[second]
        if f['mapTransformSha256']!=g['mapTransformSha256'] or f['units']!=g['units']:continue
        valid=[z for p in one for q in two if (z:=geometry.discrepancy(p,q))['status']=='conditional']
        if not valid:continue
        fit=min(v['medianEpipolarDeg']for v in valid)
        choices.append(dict(views=[f,g],laterUs=max(t,u),sources=[first[0],second[0]],minErrorDeg=fit,
                            receiverDeltaMs=(u-t)/1000,forwardAlternatives=len(valid)))
    # Reduce repetition without suppressing a second result or imposing a quota.
    counts=Counter()
    for row in sorted(choices,key=lambda r:(r['minErrorDeg'],abs(r['receiverDeltaMs']),-r['laterUs'])):
        key=(tuple(row['sources']),row['laterUs']//int(ring.MAX_SECONDS*1e6))
        row['rankInInterval']=counts[key];counts[key]+=1
    return sorted(choices,key=lambda r:(r['rankInInterval'],-r['laterUs'],tuple(r['sources'])))

def _publish(state,db,store,row,allowed):
    import joint_history
    sw._scope(row['sources'],allowed)
    views=[]
    for f in row['views']:
        at=hist.seconds(f['observedAt'])
        v=[m for t,m,raw in ring.samples(state,f['source'],at-.000001,at+.000001,'video-frame')
            if m['source']==f['source']and m['observedAt']==f['observedAt']
            and m['sha256']==f['parentSha256']==ring.digest(raw)]
        if len(v)!=1:raise ValueError('unavailable frame')
        v={k:x for k,x in v[0].items()if k!='historicalCalibration'}
        v['parentSha256']=v['sha256'];views.append(v)
    views.sort(key=lambda v:(sl.us(v['observedAt']),v['source']))
    bounds=dict(startAt=views[0]['observedAt'],endAt=views[-1]['observedAt'])
    selected=dict(views=views,audio=None,prior=None,bounds=bounds,sources=row['sources'])
    receipt=joint_history.archive_selection(store,db,selected,allowed,state)
    _,items=sw._selected(store,receipt['measure'],allowed)
    traces=timeline.from_observations(state,[x for x in items if x['kind']=='image'],allowed)
    compared=[x for x in traces if x['mode']=='cross-view-geometry']
    if len(compared)!=1 or not compared[0]['counts']['conditional']:raise ValueError('lost geometry')
    actual=compared[0]['data']['frames']
    if [{**f,'imageIds':[]}for f in actual]!=row['views']:raise ValueError('changed measurement')
    saved=timeline.save(store,db,traces,allowed)
    item=next(x for x in saved['observations']if x['timelineSummary']['mode']=='cross-view-geometry')
    extra={'inspectMovement':row['inspectMovement']} if 'inspectMovement'in row else {}
    return dict(sources=row['sources'],interval=bounds,original=receipt['original'],measure=receipt['measure'],**extra,
        senseRequestId=saved['senseRequestId'],artifactId=item['artifactId'],evidenceIds=item['evidenceIds'],
        alternatives=row['forwardAlternatives'],closestAngularFit=item['timelineSummary']['closestAngularFit'])

def search(state,db,store,cams,allowed,a,b,known,args,base,offset,limit):
    if len(cams)<2:raise ValueError('select two or more authorized cameras')
    if args.get('region')is not None:raise ValueError('camera comparison uses original whole frames')
    sw._scope(cams,allowed)
    earliest=max(a,time.time()-archive.retention(state,ring.RETENTION))
    if earliest>=b or not archive.policy(state):
        return dict(base,status='unavailable',reason='No eligible historical camera registration in this interval.',result=[],total=0)
    left=max(earliest,b-PAGE)
    # Context extends across one existing clip window. No image outside the requested range.
    start=max(earliest,left-ring.MAX_SECONDS)
    candidates,coverage=_pairs(state,cams,start,start,b)
    records=_eligible(state,candidates,start,b)
    current=[(x,y)for x,y in candidates if max(x[1],y[1])>=round(left*1e6)]
    ordered=_rank(current,records)
    from movement_windows import attach,windows,query
    from endpoint_motion import representative
    motion=attach(ordered,windows(state,records,candidates,cams,start,left,b))
    signature=sw._sha(['camera-pairs-1',cams,ordered])
    ctx=dict(base,meaning=NOTE,sequenceSha256=signature,requestedStart=hist.when(a),
        indexedFramesIncludingBoundary=coverage,eligibleFramePairs=len(current),eligibleViews=len({z for x,y in current for z in (x,y) if z in records}))
    if motion:
        best=representative(list(motion.values()))
        ctx.update(movementCandidates=len(motion),inspectMovement=query(best),
            movementBasis='Overlapping local track evidence in two views. Open inspectMovement as a history query and use measure on its result for the actual endpoints, supporting pictures and uncertainty. No identity or continuous path inferred.')
    if left>earliest:
        ctx['earlierWindow']=dict(kind='cross-view',sources=cams,knownAt=hist.when(known),limit=limit,
                         timeRange=dict(startAt=hist.when(a),endAt=hist.when(left)))
    if args.get('sequenceSha256')and args['sequenceSha256']!=signature:
        return dict(ctx,status='unavailable',reason='The available observations changed. Restart this time page.',result=[])
    result=hist.page(ordered,ctx,'cross-view',left,b,known,offset,limit,args)
    if 'nextPage'in result:
        result['nextPage'].update(sequenceSha256=signature,sources=cams,timeRange=dict(startAt=hist.when(a),endAt=hist.when(b)))
    import media_reference
    for i,row in enumerate(ordered[offset:offset+limit]):
        try:result['result'][i]=_publish(state,db,store,row,allowed)
        except (ValueError,FileNotFoundError,media_reference.MediaUnavailable):
            result['result'][i]=dict(status='unavailable',sources=row['sources'],reason='Original frame or calibration could not be verified.')
    return result
