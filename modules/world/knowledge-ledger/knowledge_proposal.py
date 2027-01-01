"""Bounded model-proposal seam. Writes to isolated derived DB only when explicitly enabled."""
import argparse,json,sys,pathlib,sqlite3,os,time
import knowledge_ledger as k
from claim_corrections import CorrectionError, record_correction, history_marks
from claim_artifacts import ArtifactError

def previous_support(c,args,semantics):
    """Comparable claims across scopes. Never treat citation reuse as identity."""
    from knowledge_relations import property_key
    wanted=property_key(args['predicate'])
    target=args.get('relationTarget')
    rows=c.execute("""SELECT a.id,a.predicate,ae.evidence_id
        FROM assertion a JOIN assertion_evidence ae ON ae.assertion_id=a.id
        WHERE a.entity_id=? AND a.semantics=?
          AND (? IS NULL OR json_extract(a.value_json,'$.targetEntity')=?)
        ORDER BY a.recorded_at DESC,a.id""",(args['entity'],semantics,target,target))
    prior={}
    for row in rows:
        if property_key(row['predicate'])==wanted:
            prior.setdefault(row['id'],set()).add(row['evidence_id'])
    return prior

def prior_conclusion(c,previous,ident):
    """Compare observations for a directed property, not names or LLM scores."""
    if not previous:
        return None
    old=c.execute("""SELECT a.id,a.scope,a.value_json,a.valid_from,a.semantics
        FROM assertion a WHERE a.id IN (SELECT value FROM json_each(?)) AND a.id<>?
        ORDER BY a.valid_from DESC,a.recorded_at DESC,a.id LIMIT 1""",
        (k.enc(list(previous)),ident)).fetchone()
    if not old:
        return None
    new=c.execute('SELECT value_json,valid_from FROM assertion WHERE id=?',(ident,)).fetchone()
    earlier=json.loads(old['value_json'])
    current=json.loads(new['value_json'])
    if old['semantics']=='entity-relation-hypothesis':
        earlier=earlier.get('detail')
        current=current.get('detail')
    if k.enc(earlier)==k.enc(current):
        comparison='same submitted detail'
    else:
        comparison='meaning requires comparison'
    return {'assertionId':old['id'],'scope':old['scope'],'value':earlier,
            'observedThrough':k.iso(old['valid_from']),
            'latestSampleAdvanced':new['valid_from']>old['valid_from'],
            'comparison':comparison,
            'note':'Compare the conclusions in context. A new sample or different wording alone does not establish a change.'}

def existing_explanation(c,args,prior,resolve_evidence):
    """Recognize moving an identical explanation between answer and basis."""
    value=args['value']
    if not isinstance(value,dict) or 'artifactLinks' in args:
        return None
    fields={'answer','basis'} & value.keys()
    if len(fields)!=1:
        return None
    field=next(iter(fields))
    if not isinstance(value[field],str) or not value[field].strip():
        return None
    alternate='basis' if field=='answer' else 'answer'
    expected={key:item for key,item in value.items() if key!=field}
    expected[alternate]=value[field]
    refs=set(args['evidenceIds'])
    candidates=[ident for ident,evidence in prior.items() if evidence==refs]
    if not candidates:
        return None
    from proposal_context import timing,proposal_key
    observation=timing(args,resolve_evidence(c,args['evidenceIds']))
    proposal_args={key:args[key] for key in ('entity','predicate','scope','evidenceIds')}
    proposal_args['value']=value
    exact=k.digest(['model-consolidation-hypothesis',proposal_key(proposal_args,observation)])
    if exact in candidates:
        return None
    proposal_args['value']=expected
    ident=k.digest(['model-consolidation-hypothesis',proposal_key(proposal_args,observation)])
    if ident not in candidates:
        return None
    row=c.execute('SELECT value_json FROM assertion WHERE id=?',(ident,)).fetchone()
    if row and row['value_json']==k.enc(expected):
        return expected


def proposal(path,args):
    from claim_receipt import check_commit
    args=dict(args)
    if 'withdrawal' in args:
        if set(args)!={'withdrawal'}:
            raise CorrectionError('send withdrawal alone without a new proposal')
        from claim_withdrawals import submit
        return submit(path,args['withdrawal'],json.loads(os.environ.get('HOUSEBOT_KNOWLEDGE_ACTOR_CONTEXT','null')))
    if 'correctsAssertionId' in args and args['correctsAssertionId'] is None:
        raise CorrectionError('expected an exact assertion identifier')
    corrects=args.pop('correctsAssertionId',None)
    typed=args.get('relationTarget') is not None
    if 'artifactLinks' in args:
        args.setdefault('evidenceIds',[])
    base={'entity','predicate','evidenceIds'}
    optional={'scope','value','relationTarget','observedRange','observedEndAt','endEvidence','expectedDurationSeconds','expectedExpiryAt','expectation','entityType','relationTargetType','observedChange','openQuestion','resolvesQuestionId','artifactLinks'}
    if 'relationTargetType' in args and not typed:
        raise ValueError('a target type requires a relationship target')
    if not base<=set(args) or set(args)-base-optional or (not typed and 'value' not in args):
        raise ValueError('invalid proposal arguments')
    args.setdefault('scope','general')
    if not all(isinstance(args[field],str) and 0<len(args[field].strip())<=160 for field in ('predicate','scope')):
        raise ValueError('invalid property labels')
    if (not isinstance(args['evidenceIds'],list) or len(args['evidenceIds'])>16 or
            (not args['evidenceIds'] and not args.get('artifactLinks'))):
        raise ValueError('evidence required')
    actor=json.loads(os.environ.get('HOUSEBOT_KNOWLEDGE_ACTOR_CONTEXT','null'))
    if not path.is_file():raise ValueError('knowledge ledger unavailable')
    c=sqlite3.connect(path.resolve().as_uri()+'?mode=rw',uri=True,timeout=5)
    c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=on')
    try:
        c.execute('BEGIN IMMEDIATE')
        from world_entities import lookup,define,entity_type,CANONICAL,KINDS
        from knowledge_relations import resolve_evidence,property_key,SEMANTICS
        created=[]
        for key in ('entity','relationTarget'):
            if key not in args:
                continue
            found=c.execute('SELECT id,kind FROM entity WHERE id=?',(args[key],)).fetchone()
            if found and found['kind'] not in CANONICAL:
                raise ValueError('Use a named entity ID for the subject and cite the source as evidence' if key=='entity'
                                 else 'Use a named entity ID for the target and cite the source as evidence')
            kind=args.get(key+'Type')
            if kind is not None and (kind not in KINDS or (found and entity_type(found)!=kind)):
                raise ValueError('entity type mismatch')
            # Supplying a name AND type is the explicit request to define it.
            # Definition, evidence resolution and assertion commit atomically.
            ident=found['id'] if found else None
            if not found and 0<len(args[key].strip())<=120:
                matches=lookup(c,args[key],kind)
                if len(matches)>1:
                    raise ValueError('use an exact entity ID to disambiguate this name')
                if matches:
                    ident=matches[0]['id']
                elif kind is not None and not args[key].strip().startswith(('entity:','pin:')):
                    info=define(c,args[key],kind)
                    ident=info['entityId']
                    if info.get('created'):
                        created.append({field:info[field] for field in ('entityId','entityType','name')})
            if not ident:
                raise ValueError('Resolve or define the subject entity first' if key=='entity' else 'Resolve or define the target entity first')
            args[key]=ident
        # Reuse the established spelling for this slot. Never infer equivalent
        # conditions by stripping dates, or merge entities from similar names.
        semantics=SEMANTICS if typed else 'model-consolidation-hypothesis'
        pred=property_key(args['predicate'])
        prior=c.execute("""SELECT predicate FROM assertion
            WHERE entity_id=? AND scope=? AND semantics=?
            ORDER BY recorded_at,id""",(args['entity'],args['scope'],semantics))
        args['predicate']=next((r['predicate'] for r in prior if property_key(r['predicate'])==pred),args['predicate'])
        # A fresh native decision may not have been synced yet. Import only the exact cited immutable receipt.
        from resolve_issued import ensure
        ensure(c,args['evidenceIds'])
        if 'artifactLinks' in args:
            from claim_artifacts import prepare
            cited={r['id'] for r in resolve_evidence(c,args['evidenceIds'])}
            args['artifactLinks'],origins=prepare(c,args['artifactLinks'],cited)
            args['evidenceIds']=[*args['evidenceIds'],*(s['evidenceId'] for s in args['artifactLinks'])]
        args['evidenceIds']=[x['id'] for x in resolve_evidence(c,args['evidenceIds'])]
        if len(args['evidenceIds'])>16:
            raise ArtifactError('select at most sixteen distinct claim citations')
        prior=previous_support(c,args,semantics)
        if typed:
            from knowledge_relations import write_relation
            result=write_relation(c,args,actor)
        else:
            alternate=existing_explanation(c,args,prior,resolve_evidence) if corrects is None else None
            if alternate is not None:
                args['value']=alternate
            ident=k.propose(c,args['entity'],args['predicate'],args['scope'],args['value'],args['evidenceIds'],actor=actor,temporal=args)
            row=c.execute('SELECT timing_json FROM proposal_submission WHERE assertion_id=? ORDER BY recorded_at LIMIT 1',(ident,)).fetchone()
            result={'status':'proposed','assertionId':ident,'evidenceIds':args['evidenceIds'],
                    'observation':json.loads(row[0]),'note':'Cited evidence supports a hypothesis. No current presence is established.'}
            if alternate is not None:
                result['sameExplanation']='An existing assertion has the same wording, evidence and timing. The explanation field changed between answer and basis.'
        result.update(entityId=args['entity'],predicate=args['predicate'],scope=args['scope'])
        if args.get('observedEndAt') and not args.get('endEvidence'):
            from proposal_context import end_view
            result['endReport']=end_view(result.get('relation') or result.get('observation') or {},time.time())
        if created:
            result['createdEntities']=created
        now=time.time()
        withdrawn=history_marks(c,now,now)
        ident=result['assertionId']
        if ident in withdrawn:
            # An idempotent retry must not create new provenance or suggest
            # that a superseded assertion is back in force.
            c.rollback()
            state='withdrawn' if withdrawn[ident].get('withdrawn') else 'corrected'
            return {'status':state,'assertionId':ident,'duplicate':True,
                    'correction':withdrawn[ident],'recorded':False,
                    'note':f'This assertion was {state}. No new assertion was recorded. Read the current entity history.'}
        if typed:
            linked=result['relation']
            result['statement']=[linked['subjectLabel'],linked['predicate'],linked['targetLabel']]
        if corrects is not None:
            result['correction']=record_correction(c,corrects,result['assertionId'],actor)
        if args.get('resolvesQuestionId'):
            from open_questions import confirm_resolution
            confirm_resolution(c,args['resolvesQuestionId'],ident)
            result['resolvedQuestionId']=args['resolvesQuestionId']
        if args.get('openQuestion'):
            result['questionId']=ident
        if 'artifactLinks' in args:
            from claim_artifacts import append,attach
            append(c,ident,args['artifactLinks'],origins,actor)
            now=time.time()
            attach(c,[result],now,now)
            if len(result.get('artifactLinks',()))!=len(args['artifactLinks']):
                raise ArtifactError('artifact links unavailable at the current cutoff')
        prior={key:ids for key,ids in prior.items() if key not in withdrawn and key!=corrects}
        result['duplicate']=result['assertionId'] in prior
        comparison=prior_conclusion(c,prior,ident)
        if comparison:
            result['priorConclusion']=comparison
        refs=set(args['evidenceIds'])
        reused={ref for ids in prior.values() for ref in ids if ref in refs}
        result['evidenceUse']={
            'previouslyCitedIds':sorted(reused),
            'firstCitedHereIds':sorted(refs-reused),
            'sameEvidenceSetAs':next((ident for ident,ids in prior.items() if ids==refs),None),
            'note':'Compared within this property across scopes. Revised claims can reuse evidence. A new citation need not be a new exposure.'}
        if len(refs)>1:
            from observation_support import support_summary
            result['evidenceUse']['support']=support_summary(resolve_evidence(c,args['evidenceIds']))
        from entity_read import citations
        related=citations(c,refs,3,now,now,exclude=args['entity'])
        if related:
            result['alsoCitedBy']=related[:3]
            result['citationNote']='Other entities use the same evidence. Use citations with evidenceId for all references. Compare before treating them as different events.'
        c.commit()
        result['commitCheck']=check_commit(path,args,result,actor)
        if actor and actor.get('kind')=='scheduled':
            if result['commitCheck'].get('status')=='matched':
                try:
                    from claim_companions import attach as partners
                    from claim_artifacts import grants
                    read_at=time.time()
                    partners(c,result,grants(),read_at,read_at)
                except Exception:
                    # The optional counterpart may be unavailable. Do not turn
                    # a committed submission into a second write or failure.
                    result['companionStatus']='unavailable'
            # Read the actual stored assertion after commit. No assignment of
            # truth, retries, extra model call or mutation of world records.
            try:
                from investigations import on_write
                on_write(c,result,time.time())
            except Exception:
                result['investigationStatus']='unavailable'
        if result['commitCheck'].get('status')=='matched' and prior and not result.get('duplicate'):
            try:
                from forecast_feedback import expose
                checked=time.time()
                expose(c,result,checked,checked)
            except Exception:
                result['forecastReviewStatus']='unavailable'
        return result
    except:
        c.rollback();raise
    finally:c.close()
def main():
    # stdout is a JSON pipe to a UTF-8 reader, independent of the host code page.
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    p=argparse.ArgumentParser();p.add_argument('--db',type=pathlib.Path,required=True);p.add_argument('--args',required=True);a=p.parse_args()
    try:print(k.enc(proposal(a.db,json.loads(a.args))))
    except Exception as e:
        error={'status':'error','error':type(e).__name__}
        if isinstance(e,(CorrectionError,ArtifactError)) or str(e) in ('observation endpoint not covered by the cited samples','observed end outside the cited samples',
                      'describe the observed ending and supply its time','select one cited receipt and source covering the end time',
                      'a question cannot resolve itself','select an existing question assertion',
                      'state the question and what new evidence could settle it','use a question assertion ID',
                      'select one cited receipt for this change','the change window must lie within the selected observation range',
                      'select a single source with a delivered interval for this change',
                      'a target type requires a relationship target','entity type mismatch',
                      'use an exact entity ID to disambiguate this name',
                      'forecast expiry precedes observation','choose expected duration or expiry',
                      'Resolve or define the subject entity first','Resolve or define the target entity first',
                      'Use a named entity ID for the subject and cite the source as evidence',
                      'Use a named entity ID for the target and cite the source as evidence',
                      'resolve both distinct entities first','unresolved evidence receipt',
                      'actual image or measured observation evidence required'):
            error['reason']=str(e)
        print(k.enc(error));sys.exit(1)
if __name__=='__main__':main()
