"""Recall an earlier expectation only after a later observation has been filed.
Read-only projection. Never feed a previous answer into a decision or mark it true.
"""
import json
import knowledge_ledger as k
from claim_corrections import active_clause
from claim_artifacts import grants
from knowledge_relations import property_key
from recorded_plots import rendered_only
from recording_uses import _sources
from proposal_context import samples
from scene_samples import RecordingIndex

def expose(c,record,at,known):
    """Attach only after an authorized, completed filing or explicit read."""
    identity=record.get('assertionId')or record.get('id')
    if not identity or record.get('correction')or record.get('duplicate'):return
    try:
        prior=compare(c,identity,at,known)
    except Exception:
        # Optional context cannot invalidate an already committed assertion.
        record['forecastReviewStatus']='unavailable'
        return
    if prior:record['priorExpectation']=prior
def _record(c,identity,at,known):
    active,bindings=active_clause(c,known)
    return c.execute(f"""SELECT a.id,a.entity_id,a.semantics,a.predicate,a.valid_from,a.scope,
            CASE WHEN a.semantics='entity-relation-hypothesis' THEN json_extract(a.value_json,'$.targetEntity') END target,
            p.recorded_at filed
         FROM assertion a JOIN proposal_submission p ON p.assertion_id=a.id
         WHERE a.id=? AND a.valid_from<=? AND a.recorded_at<=? AND p.recorded_at<=? AND {active}
         ORDER BY p.recorded_at,p.writer_key LIMIT 1""",(identity,at,known,known,*bindings)).fetchone()

def _previous(c,current,known):
    active,bindings=active_clause(c,known)
    rows=c.execute(f"""SELECT a.id,a.predicate,a.valid_from,a.scope,a.recorded_at,p.timing_json,p.recorded_at filed
      FROM assertion a JOIN proposal_submission p ON p.assertion_id=a.id
      WHERE a.entity_id=? AND a.semantics=? AND a.valid_from<? AND a.recorded_at<? AND p.recorded_at<?
       AND (CASE WHEN a.semantics='entity-relation-hypothesis' THEN json_extract(a.value_json,'$.targetEntity') END) IS ?
       AND {active}
      ORDER BY a.valid_from DESC,a.recorded_at DESC,a.id,p.recorded_at,p.writer_key""",
      (current['entity_id'],current['semantics'],current['valid_from'],current['filed'],current['filed'],current['target'],*bindings))
    want=property_key(current['predicate'])
    return next((v for v in rows if property_key(v['predicate'])==want),None)

def _inputs(c,ref,allowed):
    observations=[];scope=set();ids=set();frames=set();times=[]
    for row in c.execute("""SELECT e.* FROM evidence e JOIN assertion_evidence x ON e.id=x.evidence_id
                         WHERE x.assertion_id=?""",(ref['id'],)):
        sources=_sources(row)
        if not sources or not sources<=allowed or row['recorded_at']>ref['filed']:return None
        m=json.loads(row['metadata'])
        f=m.get('frame')or m
        if rendered_only(m)or m.get('kind')=='graph':return None
        spans=samples(row,metadata=m)
        for name,begin,end in spans:
            if name not in allowed or end>ref['filed']:return None
            times.extend([begin,end])
        for view in f.get('views')or[f]:
            if view.get('observedAt'):times.append(k.stamp(view['observedAt']))
            if view.get('parentSha256'):frames.add((view.get('source'),view.get('observedAt'),view['parentSha256']))
        if row['source_kind']=='local-scene-description' and f.get('audioCoverage'):observations.append(m)
        scope.update(sources);ids.add(row['id'])
    if not times or not ids:return None
    return dict(ids=ids,frames=frames,times=times,sources=scope,audio=observations)

def compare(c,identity,at,known,allowed=None):
    allowed=grants() if allowed is None else set(allowed)
    if not allowed:return None
    current=_record(c,identity,at,known)
    if not current:return None
    previous=_previous(c,current,known)
    if not previous:return None
    forecast=json.loads(previous['timing_json']).get('forecast')or{}
    prediction=forecast.get('expectation')
    if not prediction and not forecast.get('expectedExpiryAt'):return None
    issued=max(previous['recorded_at'],previous['filed'],k.stamp(forecast['estimateMadeAt'])if forecast.get('estimateMadeAt')else 0)
    if issued>=current['valid_from']:return None
    left=_inputs(c,previous,allowed);right=_inputs(c,current,allowed)
    if not left or not right or min(right['times'])<=issued or max(right['times'])>at:return None
    if left['ids']&right['ids']or left['frames']&right['frames']:return None
    if left['audio']and right['audio']:
        prior=RecordingIndex(left['audio'])
        if any(prior.overlaps(m)for m in right['audio']):return None
    overlap=sorted(left['sources']&right['sources'])
    if not overlap:return None
    out=dict(earlierAssertionId=previous['id'],issuedAt=k.iso(issued),nextInputFrom=k.iso(min(right['times'])),
         sources=sorted(left['sources']|right['sources']),sharedSources=overlap,scopeMatches=previous['scope']==current['scope'],
         status='unscored',read=dict(kind='assertion',assertionId=previous['id'],asof=k.iso(at),knownAt=k.iso(known)),
         note='An earlier forecast and a later filing about the same directed property. Compare the conditions and visibility. These records do not score the prediction or establish persistence between samples.')
    if prediction:out['expectation']=prediction
    if forecast.get('expectedExpiryAt'):out['expectedExpiryAt']=forecast['expectedExpiryAt']
    return out
