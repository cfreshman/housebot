"""Compare authored expectations with later, independently timed opportunities.

Use the filing clock for eligibility. A later statement can recycle an old
sample. Never label a forecast right or wrong from the citation alone.
"""
import json
import time
import knowledge_ledger as k
from claim_corrections import active_clause
from knowledge_relations import property_key, ts
from observation_support import support_summary
from proposal_context import samples, time_view
from world_entities import CANONICAL, resolve_id


def followups(c, claim, issued, at, known):
    active, binds=active_clause(c,known)
    params=(claim['entity_id'],claim['semantics'],property_key(claim['predicate']),claim['target'],
            issued,at,known,issued,at,issued,known,*binds)
    rows=c.execute(f"""
        SELECT e.id,e.source_id,e.source_kind,e.observed_at,e.metadata,
               a.id AS assertion_id,a.scope
        FROM assertion a JOIN assertion_evidence ae ON ae.assertion_id=a.id
        JOIN evidence e ON e.id=ae.evidence_id
        WHERE a.entity_id=? AND a.semantics=? AND property_key(a.predicate)=?
          AND (CASE WHEN a.semantics='entity-relation-hypothesis'
                    THEN json_extract(a.value_json,'$.targetEntity') END) IS ?
          AND a.valid_from>? AND a.valid_from<=? AND a.recorded_at<=?
          AND e.source_kind IN ('local-scene-description','decision_evidence')
          AND e.observed_at>? AND e.observed_at<=?
          AND e.recorded_at>? AND e.recorded_at<=? AND {active}
        ORDER BY e.observed_at,e.id,a.recorded_at DESC,a.id
    """,params)
    later={}
    prior_audio=None
    for r in rows:
        if r['id'] in later:
            continue
        m=json.loads(r['metadata'])
        f=m.get('frame') or m
        if not (f.get('views') or f.get('audioCoverage') or
                (f.get('source') and (f.get('frameVersion') or f.get('width')))):
            continue
        # For a multi-view packet even a non-target frame may influence the
        # comparison. Require all observed inputs to follow filing.
        input_times=[ts(v['observedAt']) for v in f.get('views') or []
                     if isinstance(v,dict) and v.get('observedAt')]
        spans=samples(r,metadata=m)
        first=min([start for _,start,_ in spans]+input_times)
        end=max([end for _,_,end in spans]+input_times)
        if first<=issued or end>at:
            continue
        if r['source_kind']=='local-scene-description' and f.get('audioCoverage'):
            from scene_samples import RecordingIndex
            if prior_audio is None:
                prior_audio=RecordingIndex(json.loads(x[0]) for x in c.execute("""
                    SELECT e.metadata FROM assertion_evidence ae JOIN evidence e ON e.id=ae.evidence_id
                    WHERE ae.assertion_id=? AND e.source_kind='local-scene-description'
                      AND e.observed_at<=? AND e.recorded_at<=?
                      AND json_extract(e.metadata,'$.frame.audioCoverage.sampleCount')>0
                """,(claim['id'],at,known)))
            if prior_audio.overlaps(m):
                continue
        later[r['id']]=(r,first,end)
    return sorted(later.values(),key=lambda entry:(entry[1],entry[2],entry[0]['id']))


def preview(item,issued):
    from entity_read import _short
    r,start,end=item
    m=json.loads(r['metadata'])
    out={'evidenceId':r['id'],'assertionId':r['assertion_id'],'scope':r['scope'],
         'source':k.observation_target(m)[0],
         'startAt':k.iso(start),'endAt':k.iso(end),
         'secondsAfterFiling':round(start-issued,6)}
    if r['source_kind']=='decision_evidence':
        out['decisionEvidenceId']=r['source_id']
        out['attribute']=_short((m.get('question') or {}).get('attribute'))
    else:
        out['descriptionExcerpt']=_short(m.get('description'))
    return out

def alternative_timelines(c, claim, issued, at, known, limit):
    """Different IDs sharing an actual cited receipt and the same property.

    Sharing a source, date or approximate location is insufficient. Keep
    candidate evidence strictly outside the forecast's own support totals.
    """
    active,bindings=active_clause(c,known)
    rows=c.execute(f"""
        WITH original AS (
            SELECT e.id FROM assertion_evidence ae JOIN evidence e ON e.id=ae.evidence_id
            WHERE ae.assertion_id=? AND e.observed_at<=? AND e.recorded_at<=?
        ), peers AS (
            SELECT a.id,a.entity_id,n.label,a.semantics,a.predicate,a.valid_from,
                   CASE WHEN a.semantics='entity-relation-hypothesis'
                        THEN json_extract(a.value_json,'$.targetEntity') END AS target,
                   ae.evidence_id AS shared_id
            FROM assertion_evidence ae JOIN original o ON o.id=ae.evidence_id
            JOIN assertion a ON a.id=ae.assertion_id
            JOIN entity n ON a.entity_id=n.id
            WHERE a.semantics=? AND property_key(a.predicate)=? AND n.kind IN (?,?,?)
              AND a.valid_from<=? AND a.recorded_at<=? AND {active}
        )
        SELECT entity_id,label,target,group_concat(DISTINCT shared_id) AS overlap,
               max(valid_from) AS latest FROM peers
        WHERE (entity_id<>? OR target IS NOT ?) AND (entity_id=? OR target IS ?)
        GROUP BY entity_id,target ORDER BY latest DESC,entity_id,target LIMIT ?
    """,(claim['id'],at,known,claim['semantics'],property_key(claim['predicate']),
         *CANONICAL,at,known,*bindings,claim['entity_id'],claim['target'],
         claim['entity_id'],claim['target'],limit+1)).fetchall()
    result=[]
    for row in rows[:limit]:
        alternate={**dict(claim),'entity_id':row['entity_id'],'target':row['target']}
        later=followups(c,alternate,issued,at,known)
        item={'entityId':row['entity_id'],'name':row['label'],
              'sharedEvidenceIds':sorted(row['overlap'].split(',')),
              'laterReceiptCount':len(later)}
        if row['target']:
            item['relationTarget']=row['target']
        if later:
            item['firstLaterCandidate']=preview(later[0],issued)
        result.append(item)
    return result,len(rows)>limit


def source_reviews(c, requests, at, known, limit, offset=0):
    """Give all forecasts on a result page one ordered scan of the receipts.

    Each forecast still has its own lower bound, measured input coverage,
    PCM exclusions, output page and measurement ranking. No decoded source
    material is cached beyond this request.
    """
    from scene_samples import RecordingIndex
    from measurement_index import MeasurementIndex
    work={}
    by_source={}
    result={}
    for forecast,issued in requests:
        originals=c.execute("""SELECT e.id,e.observed_at,e.source_kind,e.source_id,e.receipt_sha,e.metadata
            FROM assertion_evidence l JOIN evidence e ON e.id=l.evidence_id
            WHERE l.assertion_id=? AND e.observed_at<=? AND e.recorded_at<=?
            AND e.source_kind IN ('local-scene-description','decision_evidence')""",
            (forecast,at,known)).fetchall()
        sources={s for e in originals for s,_,_ in samples(e) if s}
        criteria={'kind':'expectations','forecastId':forecast,'asof':k.iso(at),'knownAt':k.iso(known)}
        out={'status':'ok','kind':'expectations','mode':'source-review',
             'filedAt':k.iso(issued),'forecastId':forecast,'sources':sorted(sources),
             'offset':offset,'asof':k.iso(at),'knownAt':k.iso(known),'result':[],
             'hasMore':False,'nextOffset':None,'nextPage':None,
             'note':'Source match only. Review coverage, visibility and wording before judging a prediction. Absence from a description is inconclusive.'}
        result[forecast]=out
        if not sources:
            continue
        audio=RecordingIndex(json.loads(e['metadata']) for e in originals if e['source_kind']=='local-scene-description')
        work[forecast]={'at':issued,'sources':sources,'criteria':criteria,'audio':audio,
                        'originals':originals,'skip':offset,
                        'measurements':MeasurementIndex(originals) if offset==0 else None}
        for source in sources:
            by_source.setdefault(source,set()).add(forecast)
    if not work:
        return result
    lower=min(v['at'] for v in work.values())
    rows=c.execute("""SELECT id,source_id,receipt_sha,metadata,source_kind,observed_at,recorded_at
        FROM evidence WHERE source_kind IN ('local-scene-description','decision_evidence')
          AND observed_at>? AND observed_at<=? AND recorded_at>? AND recorded_at<=?
        ORDER BY observed_at,id""",(lower,at,lower,known))
    for r in rows:
        m=json.loads(r['metadata'])
        spans=samples(r,metadata=m)
        present={s for s,_,_ in spans if s in by_source}
        if not present:
            continue
        f=m.get('frame') or m
        raw_times=[ts(v['observedAt']) for v in f.get('views') or []
                   if isinstance(v,dict) and v.get('observedAt')]
        start=min([a for _,a,_ in spans]+raw_times)
        end=max([b for _,_,b in spans]+raw_times)
        if end>at:
            continue
        shared_terms={}
        for forecast in set().union(*(by_source[s] for s in present)):
            task=work[forecast]
            issued=task['at']
            if min(start,r['recorded_at'],r['observed_at'])<=issued:
                continue
            if f.get('audioCoverage') and task['audio'].overlaps(m):
                continue
            common=task['sources'].intersection(present)
            if task['measurements'] is not None:
                task['measurements'].consider(r,m,common,start,end,prepared=shared_terms)
            if task['skip']:
                task['skip']-=1
                continue
            out=result[forecast]
            if len(out['result'])==limit:
                if not out['hasMore']:
                    out.update(hasMore=True,nextOffset=offset+limit,
                               nextPage={**task['criteria'],'limit':limit,'offset':offset+limit})
                continue
            out['result'].append(source_item(r,m,start,end,common,issued,task['originals']))
        if offset and all(r['hasMore'] for r in result.values()):
            break
    for forecast,task in work.items():
        if task['measurements'] is not None:
            result[forecast].update(task['measurements'].preview())
    return result


def source_review(c, forecast, issued, at, known, limit, offset=0):
    return source_reviews(c,[(forecast,issued)],at,known,limit,offset)[forecast]


def source_item(r,m,start,end,common,issued,originals):
    from entity_read import _short
    from camera_coverage import compare_cameras
    from clip_segments import applied_focus,source_description
    item={'evidenceId':r['id'],'matchingSources':sorted(common),
          'firstInputAt':k.iso(start),'lastInputAt':k.iso(end),
          'secondsAfterFiling':round(start-issued,6)}
    coverage=[]
    for original in originals:
        for camera in compare_cameras(original,r):
            if camera['source'] in common:
                coverage.append({'earlierEvidenceId':original['id'],**camera})
    if coverage:
        item['cameraCoverage']=coverage
        item['coverageNote']='Fraction of the earlier crop covered. Check alignment basis. Overlap cannot establish visibility or identity.'
    if r['source_kind']=='decision_evidence':
        q=m.get('question') or {}
        item.update(decisionEvidenceId=r['source_id'],subject=_short(q.get('subject')),
                    attribute=_short(q.get('attribute')))
    else:
        item.update(focus=_short(applied_focus(m,next(iter(common)) if len(common)==1 else None)),
                    descriptionExcerpt=_short(source_description(m,common)))
        if m.get('focusBySource'):
            item['appliedTasks']={s:_short(applied_focus(m,s)) for s in sorted(common)}
        if 'complete' in m:
            item['descriptionComplete']=m['complete']
    return item


def page(c,args,asof,limit):
    at=ts(asof)
    known=ts(args['knownAt']) if args.get('knownAt') else time.time()
    offset=args.get('offset',0)
    if type(offset) is not int or offset<0:
        raise ValueError('offset')
    base={'kind':'expectations','status':'ok','offset':offset,'asof':k.iso(at),
          'knownAt':k.iso(known),'hasMore':False,'nextOffset':None,'result':[],
          'note':'Later inputs for the same subject and property across scopes, after filing. Known audio overlap with the original is excluded. Clock times alone cannot establish independence. Check identity, view and conditions. No follow-up does not mean failure.'}
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='proposal_submission'").fetchone():
        return base
    active,bindings=active_clause(c,known)
    c.create_function('property_key',1,property_key,deterministic=True)
    clauses=['a.valid_from<=?','a.recorded_at<=?','p.recorded_at<=?',active]
    params=[at,known,known,*bindings]
    if args.get('entity'):
        match=resolve_id(c,args['entity'])
        if not match:
            return {**base,'resolved':False}
        clauses.append('a.entity_id=?')
        params.append(match)
    if args.get('forecastId'):
        clauses.append('a.id=?')
        params.append(args['forecastId'])
    if args.get('predicate'):
        clauses.append('property_key(a.predicate)=?')
        params.append(property_key(args['predicate']))
    clauses.extend(["n.kind IN (?,?,?)","json_extract(p.timing_json,'$.forecast.kind') IN ('estimated-expiry','conditional')"])
    params.extend(CANONICAL)
    forecasts=c.execute("""
        WITH visible AS (
          SELECT a.id,a.entity_id,n.label,a.predicate,a.semantics,a.scope,
                 a.valid_from,a.recorded_at AS created,p.recorded_at AS filed,p.timing_json,
                 CASE WHEN a.semantics='entity-relation-hypothesis'
                      THEN json_extract(a.value_json,'$.targetEntity') END AS target,
                 row_number() OVER(PARTITION BY a.id ORDER BY p.recorded_at,p.writer_key) AS rn
          FROM assertion a JOIN entity n ON n.id=a.entity_id
          JOIN proposal_submission p ON p.assertion_id=a.id
          WHERE """+' AND '.join(clauses)+"""
        ) SELECT * FROM visible WHERE rn=1 ORDER BY filed DESC,id LIMIT ? OFFSET ?
    """,(*params,limit+1,0 if args.get('forecastId') else offset)).fetchall()
    items=[]
    for claim in forecasts[:limit]:
        observation=json.loads(claim['timing_json'])
        estimate=observation['forecast'].get('estimateMadeAt')
        issued=max(claim['created'],claim['filed'],ts(estimate) if estimate else claim['filed'])
        if args.get('forecastId'):
            return source_review(c,claim['id'],issued,at,known,limit,offset)
        items.append((claim,observation,issued))
    opportunities=source_reviews(c,[(claim['id'],issued) for claim,_,issued in items],at,known,1)
    for claim,observation,issued in items:
        matches=followups(c,claim,issued,at,known)
        item={'entityId':claim['entity_id'],'name':claim['label'],'predicate':claim['predicate'],
              'scope':claim['scope'],'assertionId':claim['id'],'filedAt':k.iso(issued),
              'time':time_view(observation,claim['valid_from'],at),
              'laterReceiptCount':len(matches)}
        if claim['target']:
            item['relationTarget']=claim['target']
        if matches:
            item['firstFollowUp']=preview(matches[0],issued)
            if len(matches)>1:
                item['latestFollowUp']=preview(matches[-1],issued)
            item['laterSupport']=support_summary(m[0] for m in matches)
        candidates,more=alternative_timelines(c,claim,issued,at,known,limit)
        if candidates:
            item['relatedTimelines']=candidates
            item['otherMatches']=more
            item['relatedNote']='Separate identities with shared citations. Later candidates are not counted as direct matches. Use kind citations on the original evidence for all linked claims.'
        opportunity=opportunities[claim['id']]
        if opportunity.get('similarMeasurements'):
            item['similarMeasurements']=opportunity['similarMeasurements']
            item['measurementNote']=opportunity['measurementNote']
        if opportunity['sources']:
            item['reviewSourceHistory']={'kind':'expectations','forecastId':claim['id'],
                                         'asof':k.iso(at),'knownAt':k.iso(known)}
        if opportunity['result']:
            item['firstSourceOpportunity']=opportunity['result'][0]
            item['sourceNote']='Later input from the same sensor, regardless of labels. It may not cover this subject.'
        base['result'].append(item)
    if len(forecasts)>limit:
        base.update(hasMore=True,nextOffset=offset+limit)
    return base
