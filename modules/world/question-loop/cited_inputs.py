"""Recover the inputs the agent used to obtain its cited decisions.

Selection is an immutable provenance link. Only separate explicit statements
can claim that an artifact depicts a subject or bears on its identity.
"""
import json,sqlite3
from collections import defaultdict
from pathlib import Path
from contextlib import closing
import knowledge_ledger as ledger
from visual_citations import _citations

_ERRORS=(OSError,TypeError,ValueError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error)

def documents(config,pending):
    for path in dict.fromkeys(x.get('evidenceDb') for x in (config,*config.get('backends',{}).values())):
        if not path or not Path(path).is_file():continue
        ordered=sorted(pending)
        for i in range(0,len(ordered),48):
            with closing(ledger.ro(Path(path))) as db:
                rows=db.execute('SELECT id,receipt FROM decision_evidence WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id',
                    (ledger.enc(ordered[i:i+48]),)).fetchall()
            for key,raw in rows:
                pending.discard(key)
                try:
                    record=json.loads(raw)
                    ledger.verify_native(record,key)
                    yield key,record
                except _ERRORS:continue
        if not pending:break

def inputs(c,doc,scope,at,known):
    import sensory_workspace as ws
    f=doc['frame'];selection=f.get('referenceInputs')or{}
    refs=selection.get('artifactIds')or[]
    if not refs:return None
    required=set(selection.get('sources') or [])
    required.update(f.get('sources')or[])
    if not required or not required<=scope:return None
    if ledger.stamp(doc['receivedAt'])>known or ledger.stamp(doc['observedAt'])>at:return None
    for view in f.get('views') or [f]:
        if view.get('observedAt') and ledger.stamp(view['observedAt'])>at:return None
    resolved=[]
    for aid in dict.fromkeys(refs):
        item=ws._artifact(c,aid,scope,ledger.iso(at),ledger.iso(known))
        if item.get('artifactId')!=aid:return None
        group=ws._request(c,item['senseRequestId'],scope,ledger.iso(at),ledger.iso(known))
        if aid not in group['artifactIds']:return None
        required.update(group['sources']);required.update(item['sources'])
        if not required<=scope:return None
        descriptor=ws.descriptor(item)
        row={k:descriptor[k]for k in ('artifactId','senseRequestId','kind','source','observedAt','geometryId','geometryType','label','bounds','parentSize') if descriptor.get(k) is not None}
        row['sources']=descriptor['sources']
        # A mask can point back to the original image. Never treat the
        # annotated presentation itself as a calibrated acquisition.
        if item.get('geometryType')=='mask2d':
            candidates=[view for view in f.get('views')or[f]
              if aid in (view.get('derivation')or{}).get('artifactIds',[])]
            image=item['payload']['view']
            if candidates and all((view.get('derivation')or{}).get('format')=='overlay' and
                 (view.get('derivation')or{}).get('fromImageSha256')==image['sha256'] and
                 view['source']==image['source'] and view['observedAt']==image['observedAt'] for view in candidates):
                row['presentation']='overlay'
            parents=[]
            for pid in item.get('derivedFrom',[]):
                if pid not in group['artifactIds']:continue
                parent=ws._artifact(c,pid,scope,ledger.iso(at),ledger.iso(known))
                if (parent['kind']=='image' and parent['source']==image['source'] and
                    parent['observedAt']==image['observedAt'] and parent['payload']['view']['sha256']==image['sha256']):
                    parents.append(pid)
            if len(parents)==1:row['imageArtifactId']=parents[0]
        resolved.append(row)
    return resolved,required

def enrich(page,conn,state,entity,allowed,limit):
    import sensory_workspace as ws
    from claim_artifacts import grants
    scope=set(allowed)&set(grants())
    if not scope:return page
    at=ledger.stamp(page['asof']);known=ledger.stamp(page['knownAt']);offset=page['offset']
    links=defaultdict(list)
    for row in _citations(conn,entity,at,known):links[row['native']].append(row)
    if not links:return page
    records=[];sources=set()
    with ws.connection(state)as c:
        c.execute('begin')
        for native,doc in documents(ws.config(),set(links)):
            try:
                bound=inputs(c,doc,scope,at,known)
                if not bound:continue
                selected,required=bound
                checksum=ledger.digest(doc)
                for claim in links[native]:
                    if checksum!=claim['receipt_sha'] or ledger.digest(['decision_evidence',native,checksum])!=claim['evidence']:continue
                    sources.update(required)
                    for row in selected:
                        records.append(dict(**row,assertionId=claim['claim'],evidenceId=claim['evidence'],
                           decisionEvidenceId=native,judgmentType=doc['question']['type']))
            except _ERRORS:continue
    if not records:return page
    records.sort(key=lambda x:(x['observedAt'],x['assertionId'],x['artifactId'],x['decisionEvidenceId']),reverse=True)
    out=dict(total=len(records),offset=offset,result=records[offset:offset+limit],
        meaning='Inputs to decisions cited by this subject. These are provenance links only. They do not assert identity, presence or depth. Overlays and additional questions on the same image do not create independent exposures. Reopen an artifact or geometry by its ID.')
    if offset+limit<len(records):out['nextReference']=dict(entityId=entity,offset=offset+limit,limit=limit,asof=page['asof'],knownAt=page['knownAt'])
    return {**page,'sources':sorted(set(page.get('sources',[]))|sources),'citedInputs':out}
