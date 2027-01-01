"""Read-only cues from existing numeric observations. No media or model calls."""
from bisect import bisect_left
from collections import deque
from contextlib import closing
from datetime import datetime,timezone
import json,math,sqlite3
from pathlib import Path
from statistics import median

# Broker's camera retention, baseline horizon, inter-frame gap plus one native frame.
REVIEW=30.0
BASE=120.0
STEP=1.5+1/30

def utc(t):return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='microseconds')
def stamp(t):
    dt=datetime.fromisoformat(t.replace('Z','+00:00'))
    if dt.tzinfo is None:raise ValueError('offset required')
    return dt.timestamp()

def read_db(path, *, mapped=False):
    db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.25)
    db.row_factory=sqlite3.Row
    db.execute('pragma query_only=on')
    if mapped:
        from read_mapping import enable_read_mapping
        enable_read_mapping(db)
    db.execute('begin')
    return db

def cue(key,kind,src,observed,recorded,refs,summary,basis,uncertainty,actions):
    return dict(id=key,kind=kind,category='temporal',revision=1,status='active',subjectIds=[],
                observedAt=utc(observed),recordedAt=utc(recorded),sources=[src],
                evidenceIds=refs,summary=summary,basis=basis,uncertainty=uncertainty,actions=actions)

def history(key):
    return [{'tool':'get_knowledge','args':{'kind':'scenes','evidenceId':key,'detail':'full'}}]

def changes(db,begin,at,known):
    rows=db.execute("""SELECT a.id,s.recorded_at AS filed,
        json_extract(s.timing_json,'$.observedChange.kind') AS kind,
        json_extract(s.timing_json,'$.observedChange.source') AS source,
        json_extract(s.timing_json,'$.observedChange.windowStartAt') AS lo,
        json_extract(s.timing_json,'$.observedChange.windowEndAt') AS hi,
        e.id AS ref,e.source_kind
        FROM proposal_submission s JOIN assertion a ON a.id=s.assertion_id
        JOIN assertion_evidence l ON l.assertion_id=a.id JOIN evidence e ON e.id=l.evidence_id
        WHERE e.id=json_extract(s.timing_json,'$.observedChange.evidenceId')
          AND e.observed_at<=? AND e.recorded_at<=? AND s.recorded_at<=?
          AND a.valid_from<=? AND s.recorded_at>=?
          AND NOT EXISTS(SELECT 1 FROM claim_correction cc WHERE cc.prior_id=a.id AND cc.recorded_at<=?)
        ORDER BY filed,a.id""",(at,known,known,at,begin,known))
    seen=set()
    for r in rows:
        key=(r['ref'],r['source'],r['kind'])
        if key in seen or stamp(r['hi'])>at:continue
        seen.add(key)
        yield cue('change:'+r['id'],'reported_change',r['source'],stamp(r['hi']),r['filed'],[r['ref']],
            f"A {r['kind']} was reported within the {r['source']} sample.",
            dict(phase=r['kind'],fromAt=r['lo'],throughAt=r['hi'],assertionId=r['id'],namespace='knowledge.evidence'),
            'Reported only. Exact change time, cause, identity and continuity are unknown.',
            history(r['ref']) if r['source_kind']=='local-scene-description' else [])

def sound(db,begin,at,known):
    rows=db.execute("""SELECT id,recorded_at,json_extract(metadata,'$.frame.audioCoverage') AS audio
        FROM evidence WHERE source_kind='local-scene-description'
        AND observed_at BETWEEN ? AND ? AND recorded_at<=?
        AND json_extract(metadata,'$.audioIncluded')=1 ORDER BY observed_at,id""",(begin-BASE,at,known))
    seen=set()
    pending={}
    for row in rows:
        a=json.loads(row['audio'] or '{}')
        if not a.get('sampleCount') or not a.get('sha256'):continue
        src=a['source']
        start,end=map(stamp,[a['actualStartAt'],a['actualEndAt']])
        key=(src,a['sha256'])
        if key in seen or end>at:continue
        seen.add(key)
        missing=sum(stamp(z)-stamp(b) for b,z in a.get('gaps',[]))
        prior=pending.get(src)
        if missing>=.080 and a.get('status')=='partial':
            if prior and start<=prior[1]+REVIEW and missing<=prior[2]:continue
            event=cue('coverage:'+row['id'],'audio_coverage',src,end,row['recorded_at'],[row['id']],
                f"Only {a['sampleCount']/a['sampleRate']:.3f} s of sound were returned. The request has {missing:.3f} s of gaps.",
                dict(phase='unknown',fromAt=a['actualStartAt'],endExclusive=a['actualEndAt'],
                     gaps=a['gaps'],otherRunsNotReturned=a.get('otherRunsNotReturned',[]),
                     sampleCount=a['sampleCount'],namespace='knowledge.evidence'),
                'Missing coverage does not establish silence or activity.',history(row['id']))
            pending[src]=(event,end,missing)
            if end>=begin:yield event
        elif prior and a['status']=='complete' and start>=prior[1]:
            pending.pop(src)
            if end>=begin:
                old=prior[0]
                event=cue(old['id'],'audio_coverage',src,end,max(row['recorded_at'],stamp(old['recordedAt'])),
                    [old['evidenceIds'][0],row['id']],'A later, separate microphone interval was delivered in full.',
                    dict(phase='recovery',fromAt=a['actualStartAt'],endExclusive=a['actualEndAt'],
                         priorGaps=old['basis']['gaps'],namespace='knowledge.evidence'),
                    'The earlier gap remains unknown. This is sample availability only.',history(row['id']))
                event.update(status='resolved',revision=2)
                yield event

def watermarks(db,begin,at,known):
    # The pose recorder appends numeric rows, but omits UTC commit time.
    # Use earliest ledger citation to a greater/equal id as a known-by bound.
    rows=db.execute("""SELECT e.id,e.recorded_at,
        json_extract(e.metadata,'$.sourceObservationIds') AS ids,
        json_extract(e.metadata,'$.sources') AS sources
        FROM evidence e WHERE e.source_kind='daily-event-ledger'
        AND e.observed_at BETWEEN ? AND ? AND e.recorded_at<=?
        ORDER BY e.recorded_at,e.id""",(begin-BASE-2*STEP,at,known))
    ids,marks,sources=[],[],set()
    for r in rows:
        values=[x for x in json.loads(r['ids'] or '[]') if type(x) is int and x>0]
        if not values:continue
        sources.update(s for s in json.loads(r['sources'] or '[]') if isinstance(s,str) and s)
        if not ids or max(values)>ids[-1]:
            ids.append(max(values));marks.append((r['recorded_at'],r['id']))
    return ids,marks,sources

def torso(pose,aspect,width):
    if len(pose)<25:return None
    pts=[pose[j] for j in (11,12,23,24)]
    confidence=min(min(q.get('visibility') or 0,q.get('presence') or 0) for q in pts)
    if not confidence>=.65 or not all(0<=q['x']<=1 and 0<=q['y']<=1 for q in pts):return None
    a,b,c,d=[(v['x'],v['y']*aspect) for v in pts]
    def mid(u,v):return ((u[0]+v[0])/2,(u[1]+v[1])/2)
    shoulders,hips=mid(a,b),mid(c,d)
    size=math.dist(shoulders,hips)
    if size*width<12:return None
    return mid(shoulders,hips),size,confidence

def motion(obs,source,ids,marks,begin,at):
    rows=obs.execute("""SELECT id,observed_at,
        json_extract(payload,'$.captureClock') AS clock,
        json_extract(payload,'$.brokerFrameSha256') AS frame,
        json_extract(payload,'$.camera_motion.status') AS authority,
        json_extract(payload,'$.camera_motion.registrationGeneration') AS generation,
        json_extract(payload,'$.frame_width') AS w,json_extract(payload,'$.frame_height') AS h,
        json_extract(payload,'$.pose_track_ids') AS tracks,json_extract(payload,'$.poses') AS poses
        FROM observations WHERE source=? AND observed_at BETWEEN ? AND ? AND id<=?
        AND kind='pose' ORDER BY observed_at,id""",(source,utc(begin-BASE),utc(at),ids[-1]))
    hist=deque();active={};prior={};habits=[];last=None
    for row in rows:
        t=stamp(row['observed_at'])
        clock=json.loads(row['clock'] or '{}')
        epoch=(clock.get('transportEpoch'),clock.get('decoderEpoch'),row['generation'],row['w'],row['h'])
        pts=clock.get('sourcePtsSeconds')
        identity=(epoch,pts)
        if last and identity==last[0]:continue
        ok=(row['authority']=='stable' and all(epoch) and isinstance(pts,(float,int)) and bool(row['frame']))
        changed=last and (not ok or epoch!=last[0][0])
        gap=last and not changed and (not 0<pts-last[0][1]<=STEP or not 0<t-last[1]<=STEP)
        if changed:hist.clear();habits.clear()
        if changed or gap:prior={}
        last=(identity,t) if ok else None
        while hist and t-hist[0][0]>BASE:hist.popleft()
        ref=[x[1] for x in hist]
        typical=median(ref) if ref else .5
        scale=median(abs(v-typical) for v in ref) if ref else .25
        high=max(.5,typical+scale)
        current={}
        proven,witness=marks[bisect_left(ids,row['id'])]
        if proven<t:
            prior={};last=None
            continue
        if ok:
            for alias,pose in zip(json.loads(row['tracks'] or '[]'),json.loads(row['poses'] or '[]')):
                if alias is None:continue
                measurement=torso(pose,row['h']/row['w'],row['w'])
                if measurement:current[alias]=(*measurement,t,pts,row['id'],None)
        for alias in list(active):
            if alias not in current or alias not in prior:
                event=active.pop(alias)
                event['basis']['followUp']={'phase':'unknown','at':utc(t),'knownByEvidenceId':witness,
                    'reason':'source change' if changed else 'sampling gap' if gap else 'track support lost'}
                event.update(revision=2,recordedAt=utc(proven))
                event['evidenceIds'].append('observations:'+str(row['id']))
        for alias,point in list(current.items()):
            if alias not in prior:continue
            old=prior[alias]
            center,size,conf=point[:3]
            delta=(center[0]-old[0][0],center[1]-old[0][1])
            length=math.hypot(*delta)
            speed=2*length/((size+old[1])*(pts-old[4]))
            hist.append((t,speed))
            current[alias]=(*point[:-1],(delta,speed,old[:6]))
            if old[-1] is None:continue
            direction,prev_speed,first=old[-1]
            if alias in active and max(speed,prev_speed)<min(.25,typical):
                event=active.pop(alias)
                event.update(status='resolved',revision=2,recordedAt=utc(proven))
                event['basis']['followUp']={'phase':'offset','at':utc(t),'knownByEvidenceId':witness,
                    'meaning':'two low-motion intervals'}
                event['evidenceIds'].extend(['observations:'+str(z) for z in (old[5],row['id'])])
                continue
            if not length or not math.hypot(*direction) or min(speed,prev_speed)<.25 or max(speed,prev_speed)<high:
                continue
            cosine=(direction[0]*delta[0]+direction[1]*delta[1])/(length*math.hypot(*direction))
            displacement=math.dist(center,first[0])/median([size,old[1],first[1]])
            if cosine<.75 or displacement<1.0:continue
            unit=(delta[0]/length,delta[1]/length)
            if alias in active:
                before=active[alias]['basis']['direction']
                if unit[0]*before[0]+unit[1]*before[1]>=.75:
                    continue
                old_event=active.pop(alias)
                old_event.update(status='resolved',revision=2,recordedAt=utc(proven))
                old_event['basis']['followUp']={'phase':'reorientation','at':utc(t),'knownByEvidenceId':witness}
                old_event['evidenceIds'].append('observations:'+str(row['id']))
            habits=[h for h in habits if t-h[0]<REVIEW]
            if any(math.dist(h[1],center)<max(size,h[2]) and h[3][0]*unit[0]+h[3][1]*unit[1]>=.75 for h in habits):
                continue
            habits.append((t,center,size,unit))
            if t<begin:continue
            refs=['observations:'+str(x[5]) for x in (first,old,point)]
            event=cue('motion:'+refs[-1]+':'+str(alias),'motion',source,t,proven,refs,
                f"{source}: the tracked torso centre shifted {displacement:.1f} torso lengths in the image across three samples.",
                dict(phase='onset',namespace='observations.sqlite:observations.id',
                     knownByEvidenceId=witness,knownByMethod='append prefix, upper bound',
                     fromAt=utc(first[3]),throughAt=utc(t),sensor='receiver arrival and relative source PTS',
                     speedThreshold=round(high,3),baselinePairs=len(ref),direction=[round(v,4) for v in unit],
                     speeds=[round(prev_speed,3),round(speed,3)],units='image torso lengths per second',
                     agreement=round(cosine,3),confidenceFloor=round(min(conf,old[2],first[2]),3)),
                'Camera-local estimates. No identity, depth, action or later presence is established.',
                [{'tool':'get_knowledge','args':{'kind':'scenes','source':source,'since':utc(first[3]),'until':utc(t)}}])
            if at-first[3]<REVIEW and 1<=t-first[3]<=10:
                event['actions'].append({'tool':'describe_scene','args':{'source':source,
                    'timeRange':{'startAt':utc(first[3]),'endAt':utc(t)}}})
            active[alias]=event
            yield event
        prior=current

def temporal_cues(state, *, as_of, known_at, since=None, limit=None, map_knowledge=False):
    """UTC-bounded replay. Defaults to the last retained camera interval."""
    state=Path(state)
    known=stamp(known_at)
    at=min(known,stamp(as_of))
    begin=stamp(since) if since else at-REVIEW
    if begin>at or (limit is not None and (type(limit) is not int or limit<1)):
        raise ValueError('invalid query range or limit')
    path=state.parent/'research/knowledge-ledger-stage/knowledge-live-candidate.sqlite'
    result={}
    with closing(read_db(path,mapped=map_knowledge)) as db:
        for function in (sound,changes):
            for signal in function(db,begin,at,known):
                result[signal['id']]=signal
        ids,marks,sources=watermarks(db,begin,at,known)
    if ids and (state/'observations.sqlite').exists():
        with closing(read_db(state/'observations.sqlite')) as obs:
            for src in sorted(sources):
                for signal in motion(obs,src,ids,marks,begin,at):
                    if at-stamp(signal['basis']['fromAt'])>=REVIEW:
                        signal['status']='resolved'
                    signal['basis']['statusMeaning']='camera review opportunity, not current activity'
                    result[signal['id']]=signal
    return sorted(result.values(),key=lambda x:(x['recordedAt'],x['id']),reverse=True)[:limit]

