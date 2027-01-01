"""Ground optional placement actions in exact object citations, never a free text search alone."""
from collections import Counter
from functools import lru_cache
from pathlib import Path
from contextlib import closing
import json,math
import knowledge_ledger as k
from claim_corrections import active_clause
from related_entities import words

MODE='physical-referent'
CHOICES={'floor':'The named item itself is the Box target and appears to stand upright on the floor with its base visible.',
         'target':'The named item itself is the Box target, but the full floor-contact assumption is not supported.',
         'context':'The box is for a different object, its context, contents, a related part or a negative search.',
         'unknown':'It is unclear which item, if any, the Box localizes.'}


def question(cue):
    b=cue['basis']
    # Exact untrusted evidence only. No target-dependent instructions or desired result.
    data={key:b[key]for key in ('namedSubject','citedProperty','claim','localizationTask','availableGeometry')}
    return dict(state=k.enc(data),questions=[dict(id=cue['revision'],type='choice',
       subject='Relationship of the named physical entry to the target of its cited image box',
       attribute='Which physical item was localized',
       instructions='Use only the supplied records as evidence. A citation may describe a neighbor, a part or an object on a supporting surface. Distinguish the box target from its surroundings. Use unknown if the target or association is uncertain.',
       criteria=CHOICES)])


@lru_cache(maxsize=256)
def _support(state,key,sha,map_hash,db):
    # Only previously committed, optically bound numerical receipts. A changed
    # map or receipt has a different identity. No call to a model or camera.
    from spatial_ray_search import decision_record,decision_ray
    from floor_contact import floor_contact,empirical_support
    from decision_views import selected_view
    from spatial_query import map_transform
    from sensory_workspace import config
    r=decision_record(key,[db])
    if k.digest(r)!=sha or r['answer'].get('type')!='box':return None
    view=selected_view(r,None)
    if not view or view.get('annotated'):return None
    ray=decision_ray(state,key,view['source'],{view['source']},[db])
    if ray['mapTransformSha256']!=map_hash:return None
    mesh=config().get('scanMesh')
    surface=empirical_support(state,ray)
    floor=floor_contact(state,ray,full_box=True,standing_on_floor=True,mesh=mesh)
    opts={}
    if floor.get('status')=='conditional':
        opts['floor-contact']={'centerXYZ':floor['centerXYZ'],'assumption':floor['assumption'],
             'axisOverhangPx':floor['uncertainty']['axisOverhangParentPx']}
    if surface.get('status')=='conditional':
        opts['scan-landmarks']={'centerXYZ':surface['centerXYZ'],'sampleCount':surface['landmarks']['count'],
              'range':surface['uncertainty']['fullRange'],'assumption':surface['assumption']}
    if not opts:return None
    return view['source'],r['observedAt'],opts,r['question'],r['answer']


def scan(c,state,db,scope,at):
    active,params=active_clause(c,at)
    sql=f"""SELECT n.id AS entity,n.label,a.id AS claim_id,a.predicate,a.value_json,a.recorded_at,
      e.id AS evidence,e.source_id,e.receipt_sha,e.observed_at,e.recorded_at AS acquired,e.metadata
      FROM entity n JOIN assertion a ON a.entity_id=n.id
      JOIN assertion_evidence l ON l.assertion_id=a.id JOIN evidence e ON e.id=l.evidence_id
      WHERE n.kind='physical-entity' AND a.semantics IN ('model-consolidation-hypothesis','entity-relation-hypothesis')
        AND a.recorded_at<=? AND a.valid_from<=? AND e.recorded_at<=? AND e.observed_at<=?
        AND {active}
        AND e.source_kind='decision_evidence' AND json_extract(e.metadata,'$.question.type')='box'
        AND NOT EXISTS(SELECT 1 FROM assertion existing WHERE existing.entity_id=n.id
             AND existing.semantics='named-spatial-pin' AND existing.valid_from<=? AND existing.recorded_at<=?)
      ORDER BY n.id,e.observed_at,a.id"""
    selected={}
    for row in c.execute(sql,(at,at,at,at,*params,at,at)):
        meta=json.loads(row['metadata'])
        src=meta.get('targetSource') or meta.get('source')
        if src not in scope['sources']:continue
        try:
            support=_support(Path(state),row['source_id'],row['receipt_sha'],scope['map'],db)
        except (ValueError,KeyError,AttributeError,TypeError,ArithmeticError,ImportError,OSError):
            continue
        if not support:continue
        source,when,opts,q,a=support
        if source!=src or k.stamp(when)>at:continue
        name=row['label'];target=q['subject']
        terms,asked=words(name),words(target)
        rank=(len(terms & asked)/max(1,len(terms|asked)),a.get('confidence') or 0,row['observed_at'])
        if row['entity'] in selected and rank<=selected[row['entity']][0]:continue
        claim=json.loads(row['value_json'])
        # Text head classifies the association. Keep numeric candidates separate.
        facts=dict(judgmentType=MODE,semanticScreenOnly=True,assertionIds=[row['claim_id']],
            namedSubject=name,citedProperty=row['predicate'],claim=claim,
            localizationTask={key:q[key]for key in ('subject','instructions','attribute')},
            decisionEvidenceId=row['source_id'],availableGeometry=list(opts),
            placementOptions=opts,mapTransformSha256=scope['map'])
        uid=k.digest([MODE,row['entity']])
        selected[row['entity']]=(rank,dict(id=uid,kind='linked-box',category='placement-opportunity',status='active',
             subjectIds=[row['entity']],observedAt=when,recordedAt=k.iso(max(row['recorded_at'],row['acquired'])),
             revision=k.digest([uid,facts]),evidenceIds=[row['evidence']],basis=facts,sources=[source],
             summary='A named physical subject has a cited localization and no recorded position.',
             uncertainty='A cited box can describe a different target. Position is provisional, and a measured support may belong to the background.',
             actions=[dict(tool='get_knowledge',args={'kind':'assertion','assertionId':row['claim_id']})]))
    return [v[1]for v in selected.values()]


def render(q,public,scope):
    b=q['basis'];vote=b.get('textJudgment')or{}
    if vote.get('value') not in ('floor','target'):return None
    opts=b['placementOptions']
    method='floor-contact' if vote['value']=='floor' and 'floor-contact' in opts else 'scan-landmarks'
    if method not in opts:return None
    ch=opts[method]
    public.update(mapTransformSha256=scope['map'],suggestedAction='pin_spatial_thing',
      capabilities=['get_knowledge','pin_spatial_thing'],
      summary='A cited box may locate '+b['namedSubject']+'. '+ch['assumption'],
      hypothesis={'name':b['namedSubject'],'boxTarget':b['localizationTask']['subject'],
        'decisionEvidenceId':b['decisionEvidenceId'],'assumption':ch,
        'associationAssessment':vote['value'],'modelProbability':vote['probabilities'][vote['value']]})
    public['actions'].insert(0,dict(tool='pin_spatial_thing',args=dict(entityId=q['subjectIds'][0],
         decisionEvidenceIds=[b['decisionEvidenceId']],catalog={'method':method})))
    return public
