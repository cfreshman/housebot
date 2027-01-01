"""Measure resemblance to a witnessed local appearance on subsequent recorded visits."""
import numpy as np
from collections import Counter
import time
import local_clip_broker as ring
import visual_stream as vs
import sensory_workspace as sw
from sample_lineage import us
from video_clocks import GAP

def compatible(event,m):
    clock=m.get('captureClock')or{};key=event['opticalEpoch']
    return (m.get('source')==event['source']and m.get('mediaType')=='video-frame'
        and [m.get('width'),m.get('height')]==event['parentSize']
        and key['lens']and key['transport']and key['decoder']and m.get('lensEpoch')==key['lens']
        and clock.get('transportEpoch')==key['transport'] and clock.get('decoderEpoch')==key['decoder']
        and not(event.get('registrationGeneration')and m.get('registrationGeneration')and
                event['registrationGeneration']!=m['registrationGeneration']))

def reference(event,originals):
    if event.get('version')!=vs.VERSION:return
    counts=event['samplesByPeriod']+[1]
    if len(counts)!=4 or sum(counts)!=len(event['samples']):return
    groups=[];pos=0;registration=set()
    for n in counts:
        part=[]
        for row in event['samples'][pos:pos+n]:
            selected=originals.get((row['observedAt'],row['parentSha256']))
            if not selected:return
            m,b=selected[:2]
            if not compatible(event,m)or m['sha256']!=row['parentSha256'] or ring.digest(b)!=row['parentSha256']:return
            gen=m.get('registrationGeneration')
            if row.get('registrationGeneration')and gen!=row['registrationGeneration']:return
            if gen:registration.add(gen)
            grid=vs.decode(m,b)
            if list(grid.shape[:2][::-1])!=event['gridSize']:return
            part.append(grid)
        if not part:return
        pos+=n;groups.append(part)
    if len(registration)>1:return
    early,mid,now,check=[np.median(x,axis=0)for x in groups]
    a,ca,_=vs.measure(early,mid);b,cb,_=vs.measure(mid,now);d,cd,_=vs.measure(early,now)
    jitter=np.maximum.reduce([vs.delta(now,z)[0]for z in groups[2]])
    typ=event['measured']['status']
    if typ=='continued':active=(a>=ca)&(d>=cd)&(b<cb);weight=np.minimum(a,d);prior=early
    elif typ=='recent':active=(a<ca)&(d>=cd)&(b>=cb);weight=np.minimum(b,d);prior=early
    elif typ=='returned':active=(a>=ca)&(d<cd)&(b>=cb);weight=np.minimum(a,b);prior=mid
    else:return
    matches=vs.pieces(active&(jitter<vs.limit(jitter)),weight,m,typ,nlimit=1)
    if not matches:return
    primary,mask=matches[0];frozen=event['measured']
    if primary['bounds']!=event['bounds'] or primary['cells']!=frozen['supportCells']or primary['meanDifference']!=frozen['meanDifference']:return
    record=(prior,now,mask,next(iter(registration),None))
    if compare(record,check)['fractionPreferringRecent']!=frozen['verifiedAreaFraction']:return
    return record

def compare(record,grid):
    prior,now,mask,_=record
    old=vs.delta(prior,grid)[0][mask];new=vs.delta(now,grid)[0][mask]
    return dict(fractionPreferringRecent=round(float(np.mean(new<old)),4),
        fractionTied=round(float(np.mean(new==old)),4),meanDistanceEarlier=round(float(np.mean(old)),3),
        meanDistanceRecent=round(float(np.mean(new)),3),medianClosestDistance=round(float(np.median(np.minimum(new,old))),3))

def later(state,event,record,seconds,known):
    at=us(event['laterCheckedAt'])/1.e6+seconds
    if at>known:return None,'not-yet-observed'
    half=float(GAP)/2
    rows=ring.samples(state,event['source'],at-half,min(known,at+half),'video-frame')
    if not rows:return None,'unavailable'
    t,m,b=min(rows,key=lambda r:(abs(r[0]-at),r[0]))
    if t>known or abs(t-at)>half or ring.digest(b)!=m['sha256']:return None,'unavailable'
    if not compatible(event,m)or(m.get('registrationGeneration') and record[-1] and m['registrationGeneration']!=record[-1]):
        return None,'view-changed'
    grid=vs.decode(m,b)
    return (dict(**compare(record,grid),observedAt=m['observedAt'],parentSha256=m['sha256'],
             secondsFromCheck=round(t-us(event['laterCheckedAt'])/1.e6,6),
             reportedRegistration=m.get('registrationGeneration')),m,b),'measured'

NOTE=('Separate later samples of the original changed cells, limited to the requested interval. '
      'A majority closer to either earlier appearance does not establish identity, visibility '
      'between checks, or permanent change. Unreported registration leaves motion of the camera unknown.')

def inspect(state,store,db,event,detail,allowed,originals,through):
    """Return only subsequent observations that were available by the query cutoff."""
    src=event['source'];sw._scope([src],allowed)
    then=us(event['laterCheckedAt'])/1e6
    moments=[s for s in (15,45,120)if then+s<=through]
    if not moments:return
    ref=reference(event,originals)
    if not ref:return dict(status='unavailable',reason='Original component could not be reproduced.')
    checks=[];views=[];missing=[]
    l,t,r,b=event['bounds'];w,h=event['parentSize']
    window=[(l+.25)/w,(t+.25)/h,(r-.25)/w,(b-.25)/h]
    for seconds in moments:
        record,reason=later(state,event,ref,seconds,through)
        if not record:
            missing.append(dict(secondsAfterCheck=seconds,reason=reason));continue
        metric,meta,raw=record
        crop,data=ring.image_region({k:v for k,v in meta.items()if k!='historicalCalibration'},raw,window)
        if crop['region']['pixelBounds']!=event['bounds'] or crop['parentSha256']!=meta['sha256'] or ring.digest(data)!=crop['sha256']:
            raise ValueError('changed source region')
        views.append(crop);checks.append(metric)
    if not checks:return dict(status='unavailable',missing=missing)
    interval=dict(startAt=checks[0]['observedAt'],endAt=checks[-1]['observedAt'])
    rid=sw._sha(['later-appearance-v1',detail['artifactId'],checks,missing,views])
    req=sw.envelope('later-appearance',rid,[src],interval['endAt'],interval=interval)
    with sw.connection(store,True)as c:
        parent=sw._artifact(c,detail['artifactId'],allowed)
        if parent['kind']!='visual-transition'or parent['payload']['observation']['id']!=event['id']or parent['source']!=src:
            raise ValueError('earlier appearance mismatch')
        frames=[sw.image_artifact(c,req,v,i,parents=[parent['artifactId']])for i,v in enumerate(views)]
        for f,obs in zip(frames,checks):obs['original']=dict(artifactId=f['artifactId'],format='original')
        summary=dict(source=src,interval=interval,earlierChangeArtifactId=parent['artifactId'],
            initialCheckAt=event['laterCheckedAt'],initialFraction=event['measured']['verifiedAreaFraction'],
            comparisonTo='middle'if event['measured']['status']=='returned'else 'early',
            cells=event['measured']['supportCells'],samples=checks,missing=missing)
        relationship=sw.add(c,req,'later-appearance','additional-looks',dict(measurement=summary),
              source=src,parents=[parent['artifactId'],*[f['artifactId']for f in frames]],interval=interval,
              basis=NOTE,bounds=event['bounds'],parentSize=event['parentSize'],coordinateFrame='parent pixels XYXY, exclusive right and bottom',
              laterAppearance=summary)
        req['observations']=[sw.compact(relationship)];req['evidenceIds']=relationship['evidenceIds']
        sw.finish(c,req,NOTE)
    if db:sw._new_evidence(db,store,[relationship],allowed)
    compact=[dict(observedAt=o['observedAt'],secondsFromCheck=o['secondsFromCheck'],
        fractionPreferringRecent=o['fractionPreferringRecent'],medianClosestDistance=o['medianClosestDistance'],
        original=o['original'])for o in checks]
    return dict(status='partial'if missing else'complete',senseRequestId=rid,artifactId=relationship['artifactId'],
          evidenceIds=relationship['evidenceIds'],samples=compact,missing=missing,comparisonTo=summary['comparisonTo'])
