"""Typed evidence-linked relation assertions in the existing shared KB."""
import json,math,re,time
import knowledge_ledger as k
SEMANTICS='entity-relation-hypothesis'
NOTE='Evidence-linked observed relation hypothesis, not guaranteed current truth. Expected expiry is a forecast, never an observed end.'
def ts(v):
    t=k.stamp(v)
    if not isinstance(t,(int,float)) or not math.isfinite(t):raise ValueError('invalid time')
    return t
def observed_span(row):
    """Compatibility summary. Only individual samples establish coverage."""
    from proposal_context import samples
    spans=samples(row)
    return min(lo for _,lo,_ in spans),max(hi for _,_,hi in spans)
def resolve_evidence(c,refs):
    rows=[]
    for ref in refs:
        r=c.execute('SELECT * FROM evidence WHERE id=?',(ref,)).fetchone()
        if r is None:
            found=c.execute("SELECT * FROM evidence WHERE source_kind='decision_evidence' AND source_id=?",(ref,)).fetchall()
            if len(found)!=1:raise ValueError('unresolved evidence receipt')
            r=found[0]
        if not any(v['id']==r['id'] for v in rows):rows.append(r)
    return rows
def write_relation(c,args,actor=None):
    import proposal_context as context
    subject=args['entity'];target=args['relationTarget'];pred=args['predicate'];scope=args['scope'];refs=args['evidenceIds']
    a=c.execute('SELECT * FROM entity WHERE id=?',(subject,)).fetchone();b=c.execute('SELECT * FROM entity WHERE id=?',(target,)).fetchone()
    if not a or not b or subject==target:raise ValueError('resolve both distinct entities first')
    if not all(isinstance(x,str) and 0<len(x)<=160 for x in (pred,scope)):raise ValueError('invalid relation')
    if not isinstance(refs,list) or not 1<=len(refs)<=16:raise ValueError('evidence required')
    ev=resolve_evidence(c,refs)
    if not any(r['source_kind'] in ('decision_evidence','local-scene-description','grounded-region','world-map-snapshot','sensory-artifact') for r in ev):raise ValueError('actual image or measured observation evidence required')
    observation=context.timing(args,ev)
    end=observation['observedRange']['endUnix']
    detail=args.get('value')
    if len(k.enc(detail))>4000:raise ValueError('relation detail too large')
    canonical_refs=sorted(v['id'] for v in ev)
    key=context.proposal_key({**args,'evidenceIds':canonical_refs},observation)
    old=c.execute("SELECT id,value_json FROM assertion WHERE entity_id=? AND predicate=? AND scope=? AND semantics=? AND json_extract(value_json,'$.proposalKey')=?",(subject,pred,scope,SEMANTICS,key)).fetchone()
    if old:
        ident=old['id']
        value=json.loads(old['value_json'])
        observation={field:value[field] for field in observation}
    else:
        value={'proposalKey':key,'subjectEntity':subject,'subjectLabel':a['label'],
               'targetEntity':target,'targetLabel':b['label'],'predicate':pred,
               **observation,'observationState':'observed-ended-hypothesis' if observation.get('endEvidence') else 'observed-hypothesis',
               'verificationStatus':'evidence-linked-model-hypothesis','detail':detail,
               'actorContext':actor,'note':NOTE}
        for ref in canonical_refs:
            ident=k.assertion(c,subject,a['label'],a['kind'],pred,scope,value,'proposed',SEMANTICS,end,ref)
    context.record_submission(c,ident,actor,observation)
    return {'status':'proposed','assertionId':ident,'evidenceIds':canonical_refs,
            'duplicate':bool(old),'relation':value,'note':NOTE}

def property_key(predicate):
    """Normalize formatting for lookup only. Exact labels still identify revisions."""
    return re.sub(r'[\s_]+', ' ', predicate.casefold()).strip()

def query_relations(c,args,limit):
    at=ts(args['asof']) if args.get('asof') else time.time()
    known=ts(args['knownAt']) if args.get('knownAt') else time.time()
    direction=args.get('direction','both');entity=args.get('entity');target=args.get('relationTarget');pred=args.get('predicate')
    offset=args.get('offset',0)
    if type(offset) is not int or offset<0 or direction not in ('outgoing','incoming','both'):raise ValueError('invalid relation query')
    clause=["a.semantics=?","a.valid_from<=?","a.recorded_at<=?"];params=[SEMANTICS,at,known]
    from claim_corrections import active_clause
    from proposal_context import time_view
    live,bindings=active_clause(c,known)
    clause.append(live);params.extend(bindings)
    target_sql="json_extract(a.value_json,'$.targetEntity')"
    if entity:
        if direction=='outgoing':clause.append('a.entity_id=?');params.append(entity)
        elif direction=='incoming':clause.append(target_sql+'=?');params.append(entity)
        else:clause.append('(a.entity_id=? OR '+target_sql+'=?)');params.extend([entity,entity])
    if target:clause.append(target_sql+'=?');params.append(target)
    if pred:
        c.create_function('property_key',1,property_key,deterministic=True)
        clause.append('property_key(a.predicate)=?')
        params.append(property_key(pred))
    lo=ts(args['since']) if args.get('since') else None;hi=ts(args['until']) if args.get('until') else None
    if lo is not None and hi is not None and lo>hi:raise ValueError('invalid relation time interval')
    if lo is not None:clause.append("json_extract(a.value_json,'$.observedRange.endUnix')>=?");params.append(lo)
    if hi is not None:clause.append("json_extract(a.value_json,'$.observedRange.startUnix')<=?");params.append(hi)
    where=' AND '.join(clause)
    total=c.execute('SELECT COUNT(*) FROM assertion a WHERE '+where,params).fetchone()[0]
    rows=c.execute('SELECT a.* FROM assertion a WHERE '+where+' ORDER BY a.valid_from DESC,a.recorded_at DESC,a.id LIMIT ? OFFSET ?',params+[limit,offset]).fetchall()
    result=[]
    for row in rows:
        v=json.loads(row['value_json']);r=v['observedRange'];f=v['forecast'];expires=f.get('expectedExpiryUnix')
        slot="""FROM assertion a WHERE a.semantics=? AND a.entity_id=? AND a.predicate=?
            AND a.scope=? AND json_extract(a.value_json,'$.targetEntity')=?
            AND a.valid_from<=? AND a.recorded_at<=? AND """+live
        key=(SEMANTICS,row['entity_id'],row['predicate'],row['scope'],v['targetEntity'],at,known,*bindings)
        summary=c.execute("""SELECT MIN(json_extract(value_json,'$.observedRange.startUnix')),
            MAX(json_extract(value_json,'$.observedRange.endUnix')),COUNT(*) """+slot,key).fetchone()
        latest=c.execute("SELECT id "+slot+" ORDER BY valid_from DESC,recorded_at DESC,id LIMIT 1",key).fetchone()
        records=[dict(x) for x in c.execute('SELECT e.id,e.source_kind,e.source_id,e.receipt_sha,e.observed_at,e.recorded_at FROM evidence e JOIN assertion_evidence l ON l.evidence_id=e.id WHERE l.assertion_id=? AND e.recorded_at<=? AND e.observed_at<=?',(row['id'],known,at))]
        result.append({'assertionId':row['id'],'time':time_view(v,row['valid_from'],at),'scope':row['scope'],'status':row['status'],'recordedAt':k.iso(row['recorded_at']),'relation':v,'firstObservedAt':k.iso(summary[0]),'latestObservedAt':k.iso(summary[1]),'revisionCount':summary[2],'latestRevisionId':latest['id'],'isLatestRevision':row['id']==latest['id'],'secondsSinceFirstObserved':at-summary[0],'secondsSinceLatestObserved':at-summary[1],'expectedExpiryPassed':expires is not None and at>=expires,'secondsUntilExpectedExpiry':expires-at if expires is not None else None,'evaluatedAt':k.iso(at),'evidence':records,'currentWorldPresence':'unknown'})
    from claim_artifacts import attach
    attach(c,result,at,known)
    return {'status':'ok','kind':'relations','result':result,'totalMatchingRevisions':total,'offset':offset,'hasMore':offset+len(result)<total,'evaluatedAt':k.iso(at),'knownAt':k.iso(known),'note':NOTE+' Withdrawn claims are available on the subject via entity with includeCorrected. Forecast expiry does not remove a relation.'}
