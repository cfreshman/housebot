"""Read-side accountability for continuing investigations.

The explorer supplies the conclusion. The ledger checks what is on file,
whether the cited observations exist and which identities have spatial
records. It never certifies truth from a successful write.
"""
import json
import math
from contextlib import closing

import knowledge_ledger as ledger
from claim_corrections import active_clause
from entity_read import placement_status


def _content(value):
    if isinstance(value,str):return bool(value.strip())
    if isinstance(value,(dict,list)):return bool(value)
    return isinstance(value,(int,float)) and math.isfinite(value)


def _short(s,n=136):
    if not isinstance(s,str):return s
    v=' '.join(s.split())
    return v if len(v)<=n else v[:n-1]+'…'


def describe(value):
    # Legacy facts and negative outcomes remain first-class observations.
    # Never infer an affirmative physical assertion from a failing tool.
    keys=('question','verdict','answer','basis')
    if not isinstance(value,dict) or not any(k in value for k in ('question','verdict','answer')):
        return {'state':'observation','missingFields':list(keys)}
    verdict=value.get('verdict')
    needed=list(keys)
    if verdict=='limit':needed+=['missing','nextEvidence']
    if verdict=='estimate':needed+=['confidence']
    # A free-text verdict can carry the conclusion itself. Record the
    # form the author used. Do not fabricate a second field or demand a
    # corrective write solely to repeat the same answer.
    verdict_only=('answer' not in value and isinstance(verdict,str) and bool(verdict.strip())
                  and verdict not in ('estimate','limit'))
    if verdict_only:needed.remove('answer')
    missing=[k for k in needed if not _content(value.get(k))]
    # A verdict may be an ordinary sentence. Its existence is structural.
    # Do not infer a polarity, count or confidence from free-form words.
    if not isinstance(verdict,str) and 'verdict' not in missing:
        missing.append('verdict')
    if not isinstance(value.get('question'),str) and 'question'not in missing:missing.append('question')
    if isinstance(value.get('answer'),bool) and verdict in ('yes','no') and (verdict=='yes')!=value['answer']:
        missing.append('consistent answer')
    result={'state':'incomplete' if missing else 'limit-reported' if verdict=='limit' else 'verdict-reported' if verdict_only else 'answer-reported'}
    if isinstance(verdict,str):result['verdict']=_short(verdict)
    if isinstance(value.get('question'),str):result['question']=_short(value['question'])
    if missing:result['missingFields']=missing
    return result


def _placement(c,ident,at,known):
    e=c.execute('SELECT label,kind FROM entity WHERE id=?',(ident,)).fetchone()
    if e is None or e['kind'] not in ('physical-entity','spatial-pin'):return None
    item={'entityId':ident,'name':e['label']}
    present=c.execute("""SELECT 1 FROM assertion WHERE entity_id=? AND semantics='named-spatial-pin'
                    AND valid_from<=? AND recorded_at<=? LIMIT 1""",(ident,at,known)).fetchone()
    if not present:return {**item,'state':'unplaced'}
    try:
        r,_=placement_status(c,ident,ledger.iso(at),ledger.iso(known))
        answer={**item,'state':'unresolved','recordStatus':r.get('status')}
        if r.get('mapCompatible') is False:answer['state']='different-map'
        if r.get('assertionId') and r.get('mapCompatible') is True:
            coords=r.get('centerXYZ')
            if isinstance(coords,list) and len(coords)==3 and all(isinstance(v,(float,int)) and math.isfinite(v) for v in coords):
                check=c.execute("SELECT status FROM assertion WHERE id=? AND entity_id=? AND semantics='named-spatial-pin'",(r['assertionId'],ident)).fetchone()
                if check and check['status'] in ('supported','proposed'):
                    meaning=r.get('positionKind')
                    state=(meaning if meaning in ('search-area','reverse-surface') else
                           'unresolved' if not meaning or meaning=='unspecified' else 'mapped')
                    answer.update(state=state,support=check['status'],revisionId=r['assertionId'],
                                  observedAt=r.get('observedAt'),positionKind=meaning,basis=r.get('positionBasis'))
            elif r.get('coordinatesWithheld'):answer.update(state='unavailable-in-scope')
        return answer
    except (ImportError,OSError,sqlite3.Error,ValueError,TypeError,KeyError):
        return {**item,'state':'unresolved'}


def inspect(c,assertion_id,at,known):
    active,params=active_clause(c,known)
    row=c.execute(f"""SELECT a.id,a.entity_id,a.semantics,a.value_json,a.valid_from,a.recorded_at,a.predicate,
        (SELECT count(*) FROM assertion_evidence ae WHERE ae.assertion_id=a.id) citations,
        (SELECT count(*) FROM assertion_evidence ae JOIN evidence d ON ae.evidence_id=d.id
          WHERE ae.assertion_id=a.id AND d.observed_at<=? AND d.recorded_at<=?) visible
      FROM assertion a WHERE a.id=? AND a.valid_from<=? AND a.recorded_at<=?
        AND a.semantics IN ('model-consolidation-hypothesis','entity-relation-hypothesis') AND {active}
        AND EXISTS(SELECT 1 FROM proposal_submission p WHERE p.assertion_id=a.id AND p.recorded_at<=?)""",
        (at,known,assertion_id,at,known,*params,known)).fetchone()
    if not row:return None
    content=json.loads(row['value_json'])
    relation=row['semantics']=='entity-relation-hypothesis'
    targets=[row['entity_id']]
    if relation:
        if content.get('targetEntity') and content['targetEntity'] not in targets:targets.append(content['targetEntity'])
        content=content.get('detail')
    item=describe(content)
    item.update(assertionId=row['id'],observedThrough=ledger.iso(row['valid_from']),
                citations=row['visible'],evidenceLinked=bool(row['citations']) and row['visible']==row['citations'])
    where=[p for ident in targets if (p:=_placement(c,ident,at,known))]
    if where:
        item.update(physical=where,locationOpen=any(p['state']!='mapped' for p in where))
        missing=next((p for p in where if p['state'] in ('unplaced','search-area','reverse-surface')),None)
        if missing:
            item['locate']={'tool':'sense_reference','args':{'entityId':missing['entityId'],
                 'asof':ledger.iso(at),'knownAt':ledger.iso(known)}}
    else:item['locationRequired']=False
    if not item['evidenceLinked']:item['recordStatus']='evidence-unresolved'
    elif item['state']=='limit-reported':
        item['recordStatus']='bounded-limit'
        # A missing position is a durable knowledge gap. Reopening the
        # question unconditionally would contradict the verified limit.
        item.pop('locate',None)
        item['revisit']={'missing':content['missing'],'nextEvidence':content['nextEvidence'],
                         'sourceAssertionId':row['id']}
        item['next']='Continue with a different question. Revisit this one when a changed observation or method could supply the missing evidence.'
    elif item['state']not in ('answer-reported','verdict-reported'):item['recordStatus']='observation-only'
    elif item.get('locationOpen'):item['recordStatus']='location-open'
    elif any(p.get('support')=='proposed' for p in where):item['recordStatus']='answer-with-location-estimate'
    else:item['recordStatus']='answer-on-file'
    return item


def on_write(c,result,now):
    if result.get('status')!='proposed' or (result.get('commitCheck')or{}).get('status')!='matched':return
    item=inspect(c,result['assertionId'],now,now)
    if not item:return
    item['meaning']='This checks recorded structure and linked evidence. It does not prove truth, calibrated confidence or current presence.'
    if item['state']=='verdict-reported':
        item['conclusionField']='verdict'
        item['meaning']+=' The verdict is already on file. Another assertion is unnecessary just to restate it.'
    if item.get('locationOpen') and item['recordStatus']!='bounded-limit':
        item['next']='The physical location is still open. Check the actual target, use a matching supported pin method or record the concrete measurement limit. Keep image-only regions separate.'
    elif item['recordStatus']=='observation-only':
        item['next']='This is an observation. For a new conclusion use question, verdict and basis in value. Add a separate answer if it carries more information. No need to repeat a measurement to restate it.'
    if item.get('locationRequired')is False:
        item['subjectScope']='The named subject is nonphysical. This does not register or locate a separate object mentioned in the text.'
    result['investigation']=item
    try:
        from attention_options import after_write
        more=after_write(c,result,now)
        if more:item['otherOpportunities']=more
    except (ImportError,OSError,sqlite3.Error,ValueError,KeyError,TypeError):
        # A priority estimate must never invalidate a knowledge receipt.
        item['opportunitiesStatus']='unavailable'


def continuity(db_path,c,value,actor):
    """Compare the same named case to its previous reads in this run.

    Report what really changed in memory, without claiming that unseen
    changes in the world are impossible. A focused read stays fully usable.
    """
    if not actor or actor.get('kind')!='scheduled' or not actor.get('run') or not actor.get('agent'):return None
    topic=value.get('entity') or {}
    key=topic.get('entityId')or topic.get('id')
    if not key:return None
    path=db_path.resolve().parents[1]/'question-loop-stage/procedures/procedures.sqlite'
    if not path.exists():return None
    with closing(ledger.ro(path)) as history:
        history.execute('pragma busy_timeout=90')
        prior=history.execute("""SELECT count(*),max(recorded) FROM action
          WHERE agent=? AND run=? AND tool='get_knowledge' AND json_extract(payload,'$.status')='ok'
          AND json_extract(payload,'$.operation')='entity'
          AND EXISTS (SELECT 1 FROM json_each(payload,'$.entityIds') WHERE value=?)""",
          (actor['agent'],actor['run'],key)).fetchone()
    if not prior[0]:return None
    since=ledger.stamp(prior[1])
    change=c.execute("""SELECT count(*) FROM assertion a WHERE a.entity_id=? AND a.recorded_at>?""",(key,since)).fetchone()[0]
    return {'earlierHistoryReadsThisRun':prior[0],'lastReadAt':prior[1],
            'laterDirectRecords':change,
            'basis':'Count of later assertions on this identity. A new query, linked neighbor or change in the room need not create a new direct record.'}


def recent_outcomes(c,actor,at,known,entity_id=None,limit=3):
    """Resume from the actor's last evidence-linked answers across wake boundaries.

    Read current, unwithdrawn submissions at the caller's cutoffs only. A
    subject can have many independent properties. A record of a limit is
    not a ban on a new question about the same thing.
    """
    if not actor or actor.get('kind')!='scheduled' or not actor.get('agent') or not actor.get('run'):return
    active,params=active_clause(c,known)
    query=f"""SELECT a.id,a.entity_id,a.predicate,e.label,a.semantics,a.value_json,a.valid_from,s.recorded_at,
                        json_extract(s.actor_json,'$.run') AS run
        FROM proposal_submission s JOIN assertion a ON a.id=s.assertion_id JOIN entity e ON e.id=a.entity_id
        WHERE json_extract(s.actor_json,'$.agent')=?
        AND json_extract(s.actor_json,'$.kind')='scheduled'
        AND json_extract(s.actor_json,'$.run') IS NOT NULL
        AND (? IS NULL OR a.entity_id=?) AND s.recorded_at<=? AND a.recorded_at<=? AND a.valid_from<=?
        AND {active} ORDER BY s.recorded_at DESC, a.id"""
    data=c.execute(query,(actor['agent'],entity_id,entity_id,known,known,at,*params))
    result=[];topics={};seen=set()
    for r in data:
        if r['id'] in seen:continue
        seen.add(r['id'])
        original=json.loads(r['value_json'])
        relation=r['semantics']=='entity-relation-hypothesis'
        if not isinstance(original,dict):continue
        value=original.get('detail') if relation else original
        if not isinstance(value,dict):continue
        state=describe(value)['state']
        if state not in ('answer-reported','verdict-reported','limit-reported'):continue
        target=original.get('targetEntity') if relation else None
        key=(r['entity_id'],' '.join(r['predicate'].casefold().split()),target)
        if key in topics:
            if state=='limit-reported':topics[key]['earlierLimitsOnProperty']+=1
            continue
        if len(result)>=limit:continue
        receipt=inspect(c,r['id'],at,known)
        if not receipt or not receipt['evidenceLinked']:continue
        item={'name':r['label'],'predicate':r['predicate'],'entityId':r['entity_id'],
              'assertionId':r['id'],'thisRun':actor['run']==r['run'],'observedThrough':ledger.iso(r['valid_from']),
              'verdict':receipt['verdict'],
              'status':receipt['recordStatus'],'earlierLimitsOnProperty':0}
        if isinstance(value.get('answer'),(str,int,float,bool)):item['answer']=_short(value['answer'],120)
        if state=='limit-reported' and isinstance(value['nextEvidence'],str):
            item['revisitWhen']=_short(value['nextEvidence'],210)
        if target:item['relationTarget']=target
        topics[key]=item;result.append(item)
    if result:
        return {'items':result,
           'meaning':'Your recent conclusions across runs. These are prior reports. A limit stays open for new evidence, not automatic reinspection. A later timestamp alone may not change what can be learned. Choose a different useful question if conditions are unchanged.',
           'read':'Use kind assertion with assertionId for the complete record and citations.'}


def attach(db_path,value,args):
    """Additive, read-only. Historical reads never disclose current progress."""
    if value.get('status')!='ok' or value.get('kind')not in ('entity','assertion','questions'):return value
    import os
    actor=json.loads(os.environ.get('HOUSEBOT_KNOWLEDGE_ACTOR_CONTEXT','null'))
    if not isinstance(actor,dict)or actor.get('kind')not in ('paired','scheduled','owner-cli'):return value
    at=ledger.stamp(value['asof']);known=ledger.stamp(value['knownAt'])
    historical=any(args.get(k) for k in ('asof','knownAt','since','until','offset'))
    with closing(ledger.ro(db_path))as c:
        c.execute('pragma busy_timeout=180')
        if value['kind']=='assertion':
            outcome=inspect(c,value.get('assertionId'),at,known)
            return {**value,'investigation':outcome} if outcome else value
        if historical:return value
        if value['kind']=='entity':
            prior=continuity(db_path,c,value,actor)
            if prior:value={**value,'activeInquiry':prior}
            entity=value.get('entity')or{}
            ident=entity.get('entityId')or entity.get('id')
            if ident:
                latest=recent_outcomes(c,actor,at,known,ident)
                if latest:value={'recentOutcomes':latest,**value}
            return value
        if actor.get('kind')!='scheduled' or not actor.get('run') or not actor.get('agent'):return value
        # A filtered question page must not acquire unrelated prompts from
        # another object. Its own results already contain nextEvidence.
        if args.get('query') or args.get('predicate'):return value
        entity=args.get('entity')
        if entity:
            from world_entities import resolve_id
            entity=resolve_id(c,entity)
            if not entity:return value
        recent=recent_outcomes(c,actor,at,known,entity)
        if recent:value={'recentOutcomes':recent,**value}
        if entity:return value
        # Only this authorized writer's outcomes, no input text or hidden state.
        active,params=active_clause(c,known)
        rows=c.execute(f"""SELECT a.id,a.predicate,a.entity_id,e.label,e.kind,s.recorded_at
          FROM proposal_submission s JOIN assertion a ON a.id=s.assertion_id JOIN entity e ON e.id=a.entity_id
          WHERE json_extract(s.actor_json,'$.agent')=? AND json_extract(s.actor_json,'$.run')=?
            AND json_extract(s.actor_json,'$.kind')='scheduled' AND s.recorded_at<=? AND a.recorded_at<=?
            AND a.valid_from<=? AND {active} ORDER BY s.recorded_at DESC,a.id""",
            (actor['agent'],actor['run'],known,known,at,*params)).fetchall()
        if not rows:return value
        first=rows[0]
        status=inspect(c,first['id'],at,known)
        if not status:return value
        head={'savedByThisRun':len(rows),'name':first['label'],'predicate':first['predicate'],
            'latestReceipt':status,
            'note':'These are continuing investigations. Filing a property or rereading an old observation does not by itself answer a new question. A reported limit can leave the location open.'}
        try:
            from attention_options import options
            more=options(c,actor['agent'],actor['run'],at,known)
            if more:head['otherOpportunities']=more
        except (ImportError,OSError,sqlite3.Error,ValueError,KeyError,TypeError):
            head['opportunitiesStatus']='unavailable'
        return {**value,'activeInquiry':head}
