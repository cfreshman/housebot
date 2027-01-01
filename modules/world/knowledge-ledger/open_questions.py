"""Open questions are attached to real, evidence-linked claims.
A later claim can explicitly resolve one. Correcting that later claim
removes its effect from the current view without rewriting history.
"""
import json
import re
import time
from collections import defaultdict

import knowledge_ledger as k
from claim_corrections import active_clause
from knowledge_relations import property_key,ts
from proposal_context import samples
from world_entities import CANONICAL,resolve_id


def question_fields(args):
    extra={}
    if 'openQuestion' in args:
        q=args['openQuestion']
        if not isinstance(q,dict) or set(q)!={'question','nextEvidence'} or not all(
                isinstance(t,str) and t.strip() for t in q.values()):
            raise ValueError('state the question and what new evidence could settle it')
        extra['openQuestion']={field:value.strip() for field,value in q.items()}
    if 'resolvesQuestionId' in args:
        ident=args['resolvesQuestionId']
        if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{64}',ident):
            raise ValueError('use a question assertion ID')
        extra['resolvesQuestionId']=ident
    return extra


def confirm_resolution(c,prior,replacement):
    if prior==replacement:
        raise ValueError('a question cannot resolve itself')
    active,params=active_clause(c,time.time())
    row=c.execute(f"""SELECT a.id FROM assertion a
        JOIN proposal_submission s ON s.assertion_id=a.id
        JOIN entity n ON n.id=a.entity_id
        WHERE a.id=? AND n.kind IN (?,?,?) AND {active}
          AND json_type(s.timing_json,'$.openQuestion')='object' LIMIT 1""",
        (prior,*CANONICAL,*params)).fetchone()
    if not row:
        raise ValueError('select an existing question assertion')


def evidence_methods(rows,opened=None):
    """Describe evidence that was actually cited. An attempt can be inconclusive."""
    methods={}
    for row in rows:
        meta=json.loads(row['metadata'])
        frame=meta.get('frame') or meta
        question=meta.get('question') or {}
        operation=question.get('type') if isinstance(question,dict) else None
        if not operation:
            operation='description' if row['source_kind']=='local-scene-description' else row['source_kind']
        targets=defaultdict(list)
        for source,first,last in samples(row,metadata=meta):
            targets[source].append((first,last))
        for source,spans in targets.items():
            if any(last>first for first,last in spans):
                mode='audio'
            elif len(set(spans))>1:
                mode='sampled video'
            else:
                relevant=[v for v in frame.get('views') or [frame] if v.get('source')==source]
                mode='crop' if relevant and all(v.get('region') for v in relevant) else 'single time'
            key=(source,mode,operation)
            t=max(last for first,last in spans)
            if key not in methods:
                methods[key]={'source':source,'mode':mode,'questionType':operation,
                              'receiptCount':0,'lastTime':t,'latestEvidenceId':row['id']}
                if opened is not None:
                    methods[key].update(citedBeforeOpening=0,firstCitedAfterOpening=0,sampledAfterOpening=0)
            info=methods[key]
            info['receiptCount']+=1
            if opened is not None:
                info['citedBeforeOpening' if row['first_citation']<=opened else 'firstCitedAfterOpening']+=1
                if min(first for first,last in spans)>opened:
                    info['sampledAfterOpening']+=1
            if t>info['lastTime']:
                info.update(lastTime=t,latestEvidenceId=row['id'])
    ordered=sorted(methods.values(),key=lambda d:(-d['lastTime'],d['latestEvidenceId']))
    for item in ordered:
        item['lastSampleAt']=k.iso(item.pop('lastTime'))
    return ordered

def pending(c,at,known,entity=None):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='proposal_submission'").fetchone():
        return []
    active,params=active_clause(c,known)
    records=c.execute(f"""WITH visible AS (
        SELECT a.id,a.entity_id,n.label,a.predicate,a.scope,a.valid_from,
            p.recorded_at,p.timing_json,p.actor_json,
            CASE WHEN a.semantics='entity-relation-hypothesis'
                 THEN json_extract(a.value_json,'$.targetEntity') END AS target,
            row_number() OVER(PARTITION BY a.id ORDER BY p.recorded_at,p.writer_key) AS rn
        FROM proposal_submission p JOIN assertion a ON a.id=p.assertion_id
        JOIN entity n ON n.id=a.entity_id
        WHERE a.recorded_at<=? AND a.valid_from<=? AND p.recorded_at<=?
          AND n.kind IN (?,?,?) AND {active}
          AND (json_type(p.timing_json,'$.openQuestion')='object'
               OR json_type(p.timing_json,'$.resolvesQuestionId')='text')
    )
    SELECT * FROM visible WHERE rn=1 ORDER BY recorded_at DESC,id""",
        (known,at,known,*CANONICAL,*params))
    questions=[]
    resolved=set()
    for row in records:
        timing=json.loads(row['timing_json'])
        if timing.get('resolvesQuestionId'):
            resolved.add(timing['resolvesQuestionId'])
        if timing.get('openQuestion') and (not entity or entity in (row['entity_id'],row['target'])):
            item={'questionId':row['id'],'entityId':row['entity_id'],'name':row['label'],
                  'predicate':row['predicate'],'scope':row['scope'],
                  'askedAt':k.iso(row['recorded_at']),'observedThrough':k.iso(row['valid_from']),
                  **timing['openQuestion']}
            if row['target']:
                item['relationTarget']=row['target']
            questions.append(item)
    return [item for item in questions if item['questionId'] not in resolved]


def group_topics(questions):
    """One topic row. Similar wording never resolves another question."""
    groups={}
    for item in questions:
        token=(item['entityId'],property_key(item['predicate']),item.get('relationTarget'))
        if token not in groups:
            groups[token]={**item,'questionCount':1,'openSince':item['askedAt']}
        else:
            group=groups[token]
            group['questionCount']+=1
            if ts(item['askedAt'])<ts(group['openSince']):
                group['openSince']=item['askedAt']
            group.setdefault('otherOpenQuestions',[]).append({
                field:item[field] for field in ('questionId','question','nextEvidence','askedAt','observedThrough','scope')
            })
    return list(groups.values())


def box_evidence(c,at,known):
    """Retrieve attributed, already indexed regions. Never request a frame."""
    from related_entities import words
    found=[]
    for r in c.execute("""SELECT id,source_id,observed_at,metadata FROM evidence
        WHERE source_kind='decision_evidence' AND json_extract(metadata,'$.question.type')='box'
          AND observed_at<=? AND recorded_at<=? ORDER BY observed_at DESC,id""",(at,known)):
        m=json.loads(r['metadata'])
        prompt=m.get('question') or {}
        subject=prompt.get('subject')
        source,when=k.observation_target(m)
        when=when or k.iso(r['observed_at'])
        if not source or not subject or ts(when)>at:
            continue
        found.append((words(subject),{'evidenceId':r['id'],'decisionEvidenceId':r['source_id'],
                                      'source':source,'observedAt':when,'subject':subject}))
    return found


def related_boxes(label,records,cited,methods):
    """Separate cited boxes from search leads on the same observed sources."""
    from collections import Counter
    from math import log
    from related_entities import words
    from entity_read import _short
    sources={m['source'] for m in methods if m.get('source')}
    choices=[(t,r) for t,r in records if r['source'] in sources]
    if not choices:
        return {}
    query=words(label)
    frequency=Counter(t for tokens,_ in choices for t in tokens)
    for tokens,r in choices:
        if r['evidenceId'] in cited:
            query.update(tokens)
    def total(tokens):
        return sum(log((len(choices)+1)/(frequency[t]+1)) for t in sorted(tokens))
    result={}
    ranked=[]
    for tokens,row in choices:
        entry={**row,'subject':_short(row['subject'])}
        if row['evidenceId'] in cited:
            result.setdefault('citedBoxes',[]).append(entry)
            continue
        denominator=total(query|tokens)
        score=total(query&tokens)/denominator if denominator else 0
        if score:
            ranked.append((score,entry))
    if ranked:
        ranked.sort(key=lambda x:-x[0])
        result['possibleBoxes']=[e for _,e in ranked[:3]]
    return result


def page(c,args,asof,limit):
    at=ts(asof)
    known=ts(args['knownAt']) if args.get('knownAt') else time.time()
    offset=args.get('offset',0)
    if type(offset) is not int or offset<0:
        raise ValueError('offset')
    entity=resolve_id(c,args['entity']) if args.get('entity') else None
    questions=[] if args.get('entity') and not entity else pending(c,at,known,entity)
    if args.get('predicate'):
        questions=[q for q in questions if property_key(q['predicate'])==property_key(args['predicate'])]
    if args.get('query'):
        import unicodedata
        def tokens(text):
            return set(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',text).casefold()))
        query=tokens(args['query'])
        def matches(item):
            body=' '.join(item[field] for field in ('name','predicate','question','nextEvidence','scope'))
            return query<=tokens(body) if query else args['query'].casefold() in body.casefold()
        questions=[item for item in questions if matches(item)]
    raw_count=len(questions)
    questions=group_topics(questions)
    import sqlite3
    # Apply ranking before pagination. Ties preserve the original question
    # order. The continuation fixes knownAt, including rating updates.
    try:
        from attention_options import _scores
        scores=_scores(c,known)
    except (OSError,ValueError,TypeError,ImportError,sqlite3.Error):
        scores={}
    if scores:
        for q in questions:
            q['importanceRated']=q['entityId']in scores
            q['importance']=scores.get(q['entityId'],50)
        questions.sort(key=lambda x:-x['importance'])
    batch=questions[offset:offset+limit]
    boxes=box_evidence(c,at,known) if batch else []
    c.create_function('property_key',1,property_key,deterministic=True)
    active,params=active_clause(c,known)
    for item in batch:
        used=c.execute(f"""SELECT e.id,e.metadata,e.source_kind,e.observed_at,
                min(a.recorded_at) AS first_citation
            FROM assertion a JOIN assertion_evidence ae ON ae.assertion_id=a.id
            JOIN evidence e ON e.id=ae.evidence_id
            WHERE a.entity_id=? AND property_key(a.predicate)=?
              AND a.semantics IN ('model-consolidation-hypothesis','entity-relation-hypothesis')
              AND (CASE WHEN a.semantics='entity-relation-hypothesis'
                   THEN json_extract(a.value_json,'$.targetEntity') END) IS ?
              AND a.valid_from<=? AND a.recorded_at<=? AND e.observed_at<=? AND e.recorded_at<=?
              AND {active} GROUP BY e.id ORDER BY e.observed_at,e.id""",
            (item['entityId'],property_key(item['predicate']),item.get('relationTarget'),at,known,at,known,*params))
        used=used.fetchall()
        item['citedMethods']=evidence_methods(used,ts(item['openSince']))
        item.update(related_boxes(item['name'],boxes,{r['id'] for r in used},item['citedMethods']))
    more=offset+len(batch)<len(questions)
    compare={}
    if any(item.get('citedBoxes') or item.get('possibleBoxes') for item in batch):
        compare['boxComparison']={'tool':'spatial_query','operation':'compare_boxes',
            'input':'decisionEvidenceIds takes two native Box IDs. Check labels and camera first. Pixel overlap does not establish identity or depth.'}
    return {'status':'ok','kind':'questions','result':batch,'total':len(questions),'questionCount':raw_count,
            **compare,
            'asof':k.iso(at),'knownAt':k.iso(known),'offset':offset,'hasMore':more,
            'nextOffset':offset+len(batch) if more else None,
            'nextPage':{**args,'asof':k.iso(at),'knownAt':k.iso(known),'offset':offset+len(batch),'limit':limit} if more else None,
            'note':'Grouped by subject, property and target. Counts cover distinct receipts for this topic, including earlier context. A new citation can reuse older samples. A later sample may still lack the needed view. Resolve individual questions. Possible boxes are word matches and may depict other objects.'}
