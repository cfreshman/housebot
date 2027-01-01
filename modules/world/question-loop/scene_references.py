"""A completed camera survey can supply its exact frames to later questions.

The native result is authoritative. Never register a text description as an
image, guess a nearest exposure or extend the sampled camera history.
"""
import json
from contextlib import closing
from pathlib import Path


def independent(result):
    f=result.get('frame') or {}
    return bool(result.get('requestMode')=='current-stills' and result.get('status')=='model_hypothesis'
        and f.get('views') and not f.get('referenceInputs') and not f.get('requestedRange')
        and not f.get('audioCoverage') and not result.get('audioIncluded'))


def reference(result,receipt,allowed):
    if not independent(result) or receipt.get('status')!='ok':
        return
    if receipt.get('senseRequestId')!=result.get('evidenceId'):
        return
    images=[v for v in receipt.get('observations',[]) if v.get('kind')=='image']
    views=result['frame']['views']
    if len(images)!=len(views) or not set(receipt.get('sources',[]))<=set(allowed):
        return
    order=[];refs=[]
    for i,(view,img) in enumerate(zip(views,images)):
        if (img.get('slot')!=i or img.get('source')!=view.get('source') or view['source'] not in allowed
             or img.get('observedAt')!=view.get('observedAt') or not img.get('artifactId')
             or img['artifactId'] not in receipt['artifactIds'] or result['evidenceId'] not in img.get('evidenceIds',[])):
            return
        order.append(dict(imageIndex=i,source=view['source'],observedAt=view['observedAt']))
        refs.append(dict(artifactId=img['artifactId'],format='original'))
    return dict(tool='ask_decision',references=refs,images=order,
        use='Use references as shown with your own questions. imageIndex refers to this order. If choosing a subset, index from zero in the new order. The same frames can be reopened while available. A later image is a different observation.')


def recover(state,path,result,allowed):
    """A failed optional image cache must not strand an issued still.

    Recreate metadata only after matching the committed entry. The original
    byte resolver verifies the archived input at every presentation.
    """
    import sensory_workspace as ws
    import knowledge_ledger as ledger
    if not independent(result):
        return
    ident=result['evidenceId']
    with closing(ledger.ro(Path(path))) as kb:
        row=kb.execute("SELECT source_id,receipt_sha,metadata FROM evidence WHERE id=? AND source_kind='local-scene-description'",(ident,)).fetchone()
    if not row:
        return
    original=json.loads(row[2])
    if (ledger.digest(original)!=row[1] or ledger.digest(['local-scene-description',row[0],row[1]])!=ident
        or not independent(original) or original['frame']['frameVersion']!=row[0]
        or any(original[k]!=result.get(k) for k in original)):
        return
    views=original['frame']['views']
    ws._scope([v['source'] for v in views],allowed)
    if any(v.get('annotated') or v.get('derivation') or v.get('legacyArchiveInput') for v in views):
        return
    with ws.connection(state) as c:
        if c.execute('SELECT 1 FROM requests WHERE id=?',(ident,)).fetchone():
            # Do not replace or duplicate a record that committed before
            # the caller was interrupted.
            current=ws._request(c,ident,allowed)
            if reference(result,current,allowed):
                return current
            return
    return ws.register_tool(state,path,'describe_scene',{**original,'evidenceId':ident},
        allowed_sources=allowed,inputs={})
