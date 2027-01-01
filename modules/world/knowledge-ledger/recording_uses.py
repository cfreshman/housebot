"""Reverse lookup of what a human or agent actually asserted about a recording.
Only the existing authority, with all cited sources and both clocks in scope.
"""
from collections import defaultdict
import json
from world_entities import CANONICAL
from claim_corrections import active_clause

def _sources(r):
    if r['source_kind']not in ('local-scene-description','decision_evidence','sensory-artifact'):return set()
    m=json.loads(r['metadata'])
    frame=m.get('frame')or m
    ids=set(frame.get('sources')or[])
    ids.update(v.get('source')for v in (frame.get('views')or[]))
    audio=frame.get('audioCoverage')or{}
    if audio.get('sampleCount'):ids.add(audio.get('source'))
    if not ids:ids.add(frame.get('source'))
    return ids

def uses(c,keys,at,known,allowed):
    result=defaultdict(list)
    if not keys:return result
    active,conditions=active_clause(c,known)
    query=f"""
    WITH chosen AS (
      SELECT DISTINCT assertion_id AS id FROM assertion_evidence
      WHERE evidence_id IN (SELECT value FROM json_each(?))
    )
    SELECT a.id AS aid,a.entity_id,a.predicate,n.label,
           CASE WHEN a.semantics='entity-relation-hypothesis' THEN json_extract(a.value_json,'$.targetEntity') END AS peer,
           d.id AS evidence,d.source_kind,d.metadata,d.recorded_at,d.observed_at
    FROM chosen z JOIN assertion a ON z.id=a.id JOIN entity n ON n.id=a.entity_id
    JOIN assertion_evidence l ON l.assertion_id=a.id
    JOIN evidence d ON d.id=l.evidence_id
    WHERE a.valid_from<=? AND a.recorded_at<=? AND n.kind IN (?,?,?)
      AND a.semantics IN ('model-consolidation-hypothesis','entity-relation-hypothesis') AND {active}
    ORDER BY a.valid_from DESC,a.recorded_at DESC,a.id,d.id"""
    rows=c.execute(query,(json.dumps(sorted(keys)),at,known,*CANONICAL,*conditions))
    groups={};blocked=set()
    for r in rows:
        aid=r['aid']
        if aid in blocked:continue
        sources=_sources(r)
        if (not sources or not sources<=allowed or r['recorded_at']>known or r['observed_at']>at):
            blocked.add(aid);continue
        pair=groups.setdefault(aid,(r,set(),[]))
        pair[1].update(sources)
        if r['evidence']in keys:pair[2].append(r['evidence'])
    roles=defaultdict(set)
    if groups and c.execute("select 1 from sqlite_master where type='table' and name='assertion_artifact'").fetchone():
        for link in c.execute("""select assertion_id,evidence_id,role,sources_json from assertion_artifact
                 where assertion_id in(select value from json_each(?))and recorded_at<=?
                 and observed_end<=? and artifact_recorded_at<=?""",(json.dumps(list(groups)),known,at,known)):
            sources=set(json.loads(link['sources_json']))
            if sources and sources<=allowed:
                roles[link['assertion_id'],link['evidence_id']].add(link['role'])
                groups[link['assertion_id']][1].update(sources)
    for aid,(r,sources,receipts)in groups.items():
        if aid in blocked:continue
        use=dict(assertionId=aid,entityId=r['entity_id'],name=r['label'],predicate=r['predicate'],
                 sources=sorted(sources))
        if r['peer']:use['relationTarget']=r['peer']
        for eid in receipts:
            role=roles.get((aid,eid))
            result[eid].append({**use,**({'roles':sorted(role)}if role else {})})
    return result
