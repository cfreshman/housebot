"""Where existing measured body landmarks fell relative to a changing patch."""
from pathlib import Path
from contextlib import closing
from collections import defaultdict,Counter
import sqlite3,json,hashlib,math
from sample_lineage import us
def inspect_payload(row):
    t=us(row['observed_at']);p=json.loads(row['payload'])
    clock=p.get('captureClock')or{}
    generation=p.get('camera_motion')or{}
    people=[]
    for i,pose in enumerate(p.get('poses')or[]):
        label=(p.get('pose_track_ids')or[])[i]if i<len(p.get('pose_track_ids')or[])else None
        points=[]
        for n,j in enumerate(pose):
            try:x=float(j['x']);y=float(j['y']);v=min(float(j.get('visibility',0)),float(j.get('presence',0)))
            except (TypeError,ValueError,KeyError):continue
            if 0<=x<1 and 0<=y<1 and v>=.65 and math.isfinite(v):points.append((n,x,y))
        if points:people.append((label,points))
    return dict(id=row['id'],at=t,source=row['source'],sha=p.get('brokerFrameSha256'),transport=clock.get('transportEpoch'),
        decoder=clock.get('decoderEpoch'),generation=generation.get('registrationGeneration'),
        size=[p.get('frame_width'),p.get('frame_height')],proposed=len(p.get('poses')or[]),people=people)
def history(path,source,left,right):
    points=defaultdict(list)
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=2))as c:
        c.row_factory=sqlite3.Row
        c.execute('PRAGMA query_only=on')
        for row in c.execute("select id,observed_at,source,payload from observations where source=? and kind='pose' and observed_at>=? and observed_at<=? order by observed_at,id",(source,left,right)):
            data=inspect_payload(row)
            points[data['at']].append(data)
    return points
def measured(v,index):
    epoch=v['opticalEpoch']
    w,h=v['parentSize'];l,t,u,b=v['bounds']
    phases=[]
    lengths=v['samplesByPeriod']+[1]
    names=['early','middle','recent','check']
    if sum(lengths)!=len(v['samples']):raise ValueError('sampling layout mismatch')
    for name,count in zip(names,lengths):phases.extend([name]*count)
    groups={n:dict(samples=lengths[i],exact=0,withBody=0,inside=0,unmatched=0) for i,n in enumerate(names)}
    records=[];tracks=defaultdict(list)
    for phase,s in zip(phases,v['samples']):
        group=groups[phase];stamp=us(s['observedAt'])
        matching=[]
        for r in index.get(stamp,[]):
            if (r['source']!=v['source'] or r['sha']!=s['parentSha256']or r['size']!=v['parentSize']
                or not r['transport']or not r['decoder']or r['transport']!=epoch['transport']or r['decoder']!=epoch['decoder']):continue
            gen=s.get('registrationGeneration')
            if gen and gen!=r['generation']:continue
            if v.get('registrationGeneration')and r['generation'] and v['registrationGeneration']!=r['generation']:continue
            matching.append(r)
        if len(matching)!=1:
            group['unmatched']+=1;continue
        p=matching[0]
        group['exact']+=1
        if p['people']:group['withBody']+=1
        hit=[];total=0
        for tag,parts in p['people']:
            for j,x,y in parts:
                total+=1
                selected=l<=x*w<u and t<=y*h<b
                if selected:hit.append([j,round(x*w,3),round(y*h,3)])
                if tag is not None:tracks[tag,j].append((stamp,phase,selected,p['id']))
        if hit:group['inside']+=1
        records.append(dict(phase=phase,observationId=p['id'],at=s['observedAt'],sourceHash=p['sha'],
                         proposalCount=p['proposed'],usableLandmarks=total,inside=hit))
    transitions={}
    for (_,landmark),track in tracks.items():
        for a,b in zip(track,track[1:]):
            if a[1]==b[1]or a[2]==b[2]:continue
            key=(a[1],b[1],a[2],a[3],b[3])
            transitions.setdefault(key,[]).append(landmark)
    moved=[dict(earlier=x,later=y,initiallyInside=side,observationIds=[a,b],joints=sorted(set(points)))
              for (x,y,side,a,b),points in transitions.items()]
    return dict(phaseSupport=groups,records=records,endpointDifferences=moved,
       basis='Same camera, clock epochs, exact receiver timestamp and decoded parent hash. Image coordinates and visible landmarks in the enclosing rectangle only. Local tracks can switch. Missing or weak proposals are unknown. No cause, identity or uninterrupted path established.')

def link(state,store,db,allowed,event,measurement):
    """Attach later numerical context without ever rewriting the original change or its timestamp."""
    import history_sensor as hist
    import sensory_workspace as sw
    source=event['source'];sw._scope([source],allowed)
    path=Path(state)/'observations.sqlite'
    if not path.is_file():return dict(status='no-pose-history')
    start=hist.when(hist.seconds(event['startAt'])-.000001);end=hist.when(hist.seconds(event['laterCheckedAt'])+.000001)
    signal=measured(event,history(path,source,start,end))
    if not signal['records']:return dict(status='no-exact-matching-frame')
    phases=signal['phaseSupport'];rows=signal['records'];links=signal['endpointDifferences']
    # Comparing one eligible observation per phase prevents a denser phase winning solely
    # because it offered more chances. Keep all samples in the source evidence.
    first=[]
    for group in (['early'],['middle'],['recent','check']):
        first.append(next((o for o in rows if o['phase']in group and o['usableLandmarks']>0),None))
    times=[r['observationId']if r else None for r in first]
    overlap=[len(r['inside'])if r else None for r in first]
    directions=[r for r in links if r['observationIds']==times[1:] and len(r['joints'])>=2]
    desc=dict(status='measured',matchedFrames=len(rows),sampledFrames=sum(v['samples']for v in phases.values()),
              framesWithUsablePoints=sum(v['withBody']for v in phases.values()),framesWithPointsInBox=sum(v['inside']for v in phases.values()),
              firstUsableObservationIds=times,landmarksInside=overlap,
              phaseOrder=['early','middle','later'],sameTrackEndpointDifferences=directions)
    rid=sw._sha(['observed-body-and-patch-v1',measurement['artifactId'],signal])
    iv={'startAt':event['startAt'],'endAt':event['laterCheckedAt']}
    req=sw.envelope('region-pose-support',rid,[source],iv['endAt'],interval=iv)
    with sw.connection(store,True)as c:
        previous=sw._artifact(c,measurement['artifactId'],allowed)
        if previous['kind']!='visual-transition' or previous['payload']['observation']['id']!=event['id'] or previous['source']!=source:
            raise ValueError('comparison evidence binding changed')
        obj=sw.add(c,req,'region-pose-support','coordinates',dict(correspondence=signal),
               source=source,interval=iv,parents=[previous['artifactId']],bodyOverlap=desc,
               bounds=event['bounds'],parentSize=event['parentSize'],coordinateFrame='parent image pixels XYXY, exclusive right and bottom',basis=signal['basis'])
        req['observations']=[sw.compact(obj)];req['evidenceIds']=obj['evidenceIds']
        sw.finish(c,req,signal['basis'])
    if db:sw._new_evidence(db,store,[obj],allowed)
    return dict(**desc,artifactId=obj['artifactId'],evidenceIds=obj['evidenceIds'],senseRequestId=rid)
