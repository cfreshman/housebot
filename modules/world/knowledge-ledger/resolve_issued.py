"""Resolve an existing evidence ID by origin, inside the proposal transaction.

No inference or acquisition. Registration uses the immutable original descriptor.
A decision receipt, a measurement, an artifact and an entity remain different IDs.
"""
from pathlib import Path
import os,sys,time,json,sqlite3
import knowledge_ledger as ledger
from knowledge_relations import resolve_evidence
from claim_artifacts import grants

def _register(c,missing):
    state=Path(os.environ.get('HOUSEBOT_STATE',''))
    allowed=grants()
    if not allowed or not state.is_absolute() or not c.in_transaction:raise ValueError('unresolved evidence receipt')
    module=str(Path(__file__).resolve().parents[1]/'question-loop-stage')
    if module not in sys.path:sys.path.insert(0,module)
    import sensory_workspace as sw
    at=time.time();scope=dict(allowed_sources=sorted(allowed),asof=at,known_at=at)
    # An evidence key may also appear on contextual children. Only its
    # original authoring artifact has the matching full descriptor digest.
    targets={}
    with sw.connection(state)as reader:
        values=reader.execute("""select a.id,r.value eid from artifacts a, json_each(a.doc,'$.evidenceIds') r
                   where r.value in (select value from json_each(?))""",(json.dumps(sorted(missing)),)).fetchall()
        for hit in values:
            original=sw._get(reader,'artifacts',hit['id'])
            core={key:value for key,value in original.items()if key!='evidenceIds'}
            expected=ledger.digest(['sensory-artifact',hit['id'],ledger.digest(core)])
            if expected!=hit['eid']:continue
            artifact=sw._artifact(reader,hit['id'],sorted(allowed),at,at)
            if (artifact.get('artifactId')!=hit['id']or
                sw._sha({k:v for k,v in original.items() if k not in ('artifactId','geometryId','evidenceIds','recordedAt')})!=hit['id']):
                raise ValueError('unresolved evidence receipt')
            descriptor=sw.descriptor(artifact)
            sensors=set(descriptor.get('sources')or[])
            if not sensors or not sensors<=allowed:raise ValueError('unresolved evidence receipt')
            if expected in targets and hit['id']!=targets[expected]:raise ValueError('unresolved evidence receipt')
            targets[expected]=hit['id']
    if set(targets)!=missing:raise ValueError('unresolved evidence receipt')
    for ref,artifact in targets.items():
        if sw.ensure_evidence(c,state,artifact,**scope)!=ref:raise ValueError('unresolved evidence receipt')
        record=resolve_evidence(c,[ref])[0]
        if record['source_kind']!='sensory-artifact' or record['source_id']!=artifact:raise ValueError('unresolved evidence receipt')

def ensure(c,refs):
    pending=set()
    for ref in dict.fromkeys(refs):
        try:resolve_evidence(c,[ref])
        except ValueError:
            from spatial_pin import model_receipts,import_model
            try:records=model_receipts([ref])
            except ValueError as problem:
                if str(problem)!='unknown decision receipt ID':raise
                pending.add(ref)
            else:
                for ident,receipt in records:import_model(c,ident,receipt)
    if pending:_register(c,pending)
