"""Render compact signed evidence at the point where the explorer reads a claim.

No new sensing, similarity matching, model input or new world assertion.
Only public questions and the typed answers to the cited native measurements.
"""
import json
import os
import sqlite3
from collections import OrderedDict

import knowledge_ledger as ledger


def _inputs(m,granted,through):
    views=m.get("views") or [m]
    roots=[]
    sources=set(m.get("sources") or [])
    for v in views:
        source=v.get("source")
        seen=v.get("observedAt") or m.get("observedAt")
        digest=v.get("parentSha256") or v.get("sha256")
        if not source or not seen or not digest or ledger.stamp(seen)>through:
            return None
        sources.add(source)
        roots.append((source,seen,digest))
    audio=m.get("audioCoverage") or {}
    if audio:
        end=audio.get("actualEndAt")
        if not end or ledger.stamp(end)>through:
            return None
        sources.add(audio.get("source"))
        roots.append((audio.get("source"),end,audio.get("sha256")))
    if not sources or not sources<=granted:
        return None
    # Equal parent and sample time establish re-use, not independence elsewhere.
    return tuple(roots),sorted(sources)


def recorded_image_match(meta):
    """What the signed exposure recorded. Do not certify current geometry here."""
    import re
    def digest(s):
        return isinstance(s,str) and re.fullmatch('[a-f0-9]{64}',s)
    if (meta.get('question')or{}).get('type')!='box' or meta.get('annotated'):return False
    witness=meta.get('decisionRayWitness')or meta.get('staticWorldProjection')or{}
    alignment=witness.get('alignment')or{}
    parent=meta.get('parentSha256')or(meta.get('sha256')if not meta.get('region')else None)
    if not (alignment.get('verifiedSameView') is True and
            (alignment.get('sameViewEvidence')or{}).get('status')=='stable' and
            digest(parent) and alignment.get('frameSha256')==parent and
            meta.get('source') and meta['source']==alignment.get('source') and
            meta.get('observedAt') and meta['observedAt']==alignment.get('observedAt') and
            meta.get('lensEpoch') and meta['lensEpoch']==alignment.get('lensEpoch') and
            alignment.get('registrationGeneration') and digest(alignment.get('registrationSha256')) and
            digest(witness.get('mapTransformSha256'))):return False
    lens=meta.get('lensContext')or{}
    return not lens or (lens.get('cameraGeometryValid')is True and lens.get('phase')=='settled' and
        lens.get('cameraGeometryAuthority')=='independent-camera-registration' and
        lens.get('epoch')==alignment['lensEpoch'] and lens.get('registrationSha256')==alignment['registrationSha256'] and
        lens.get('cameraRegistrationGeneration')==alignment['registrationGeneration'])


def _decision(meta,answer):
    item=meta["question"]
    fields={"subject":item["subject"],"attribute":item["attribute"],"type":answer["type"]}
    kind=answer["type"]
    if kind=="choice":
        winner=answer.get("value")
        fields["value"]=winner
        fields["weights"]=answer.get("probabilities")
        definition=(item.get("criteria") or {}).get(winner)
        if definition:
            fields["meaning"]=definition
    elif kind=="box":
        fields["normalizedXYXY"]=answer.get("box")
        fields["boxQuality"]=answer.get("confidence")
        fields["qualityType"]=answer.get("confidenceType")
        if meta.get("boxMeasurement",{}).get("parentPixelBounds"):
            fields["parentPixels"]=meta["boxMeasurement"]["parentPixelBounds"]
    else:
        fields["answer"]=answer
    if item.get("imageIndex") is not None:
        fields["imageIndex"]=item["imageIndex"]
    if (meta.get("region") or {}).get("normalized"):
        fields["region"]=meta["region"]["normalized"]
    return fields


def attach(c,value,granted,actor=None):
    if value.get("kind") not in ("entity","assertion") or value.get("status")!="ok" or not value.get("result"):
        return value
    at=ledger.stamp(value["asof"])
    known=ledger.stamp(value["knownAt"])
    claims=[r.get('id') for r in value['result'] if r.get('id') and not r.get('correction')]
    if not claims or not granted:
        return value
    # On a named history present the latest relevant claim per property.
    # Other claims remain directly available by assertionId at the same cutoffs.
    targets=[]
    fields=set()
    for r in value['result']:
        if r.get('id') not in claims:continue
        key=(r.get('entity_id'),r.get('predicate'),r.get('scope'))
        if key in fields:continue
        fields.add(key)
        targets.append(r['id'])
    rows=c.execute("""
      SELECT x.assertion_id,d.id,d.metadata,d.observed_at,d.source_id,
        a.value_json,a.recorded_at
      FROM assertion_evidence x CROSS JOIN evidence d ON d.id=x.evidence_id
      CROSS JOIN assertion_evidence l ON l.evidence_id=d.id
      CROSS JOIN assertion a ON a.id=l.assertion_id CROSS JOIN entity n ON n.id=a.entity_id
      WHERE x.assertion_id IN (SELECT value FROM json_each(?))
        AND d.source_kind='decision_evidence' AND d.observed_at<=? AND d.recorded_at<=?
        AND n.kind='source-local-query-topic' AND a.semantics='frame-hypothesis'
        AND a.valid_from<=? AND a.recorded_at<=?
      ORDER BY d.observed_at DESC,d.id,x.assertion_id
    """,(json.dumps(targets),at,known,at,known)).fetchall()
    roots=OrderedDict()
    grouped=OrderedDict()
    exact=[]
    sources=set()
    for r in rows:
        m=json.loads(r['metadata'])
        answer=json.loads(r['value_json'])
        if answer.get('type')!=m.get('question',{}).get('type'):continue
        origin=_inputs(m,granted,at)
        if not origin:continue
        evidence_id=r['id']
        if evidence_id in grouped:
            grouped[evidence_id]['claims'].append(targets.index(r['assertion_id']))
            continue
        key,devices=origin
        sources.update(devices)
        if key not in roots:
            roots[key]={"sources":devices,"observedAt":m.get("observedAt") or ledger.iso(r['observed_at'])}
            if len(key)>1:
                roots[key].update(inputs=len(key),firstAt=min(key,key=lambda x:ledger.stamp(x[1]))[1],
                                  lastAt=max(key,key=lambda x:ledger.stamp(x[1]))[1])
        item=_decision(m,answer)
        if recorded_image_match(m):
            exact.append(dict(source=m['source'],observedAt=m['observedAt'],target=m['question']['subject'],
              decisionEvidenceId=r['source_id'],evidenceId=evidence_id))
        grouped[evidence_id]={"claims":[targets.index(r['assertion_id'])],"selection":list(roots).index(key),**item}
    if not grouped:return value
    bundle={"claimIds":targets,"selections":list(roots.values()),"judgments":grouped,"sources":sorted(sources),
       "basis":"Original cited answers. Keys are evidenceIds. Zero-based claim and selection indexes. A shared selection reuses the same parent sample or samples, possibly in different crops. A forced rectangle does not establish presence. Read a single decision for exact wording and optics."}
    if exact:
        bundle['recordedObjectBearings']=dict(result=exact,
          meaning='These box receipts record stable optical alignment on their exact images. A camera status snapshot taken separately does not govern them. Use best_position_object with the original decisionEvidenceIds to recheck retained registration and depth for one subject. Depth and identity remain uncertain.')
    if value['kind']=='entity':
        from observed_targets import claim_targets
        cues=claim_targets(c,value,granted)
        if cues:
            bundle['boxTargets']=cues
            bundle['sources']=sorted(sources|set(cues['sources']))
    if actor and actor.get('kind')=='scheduled' and actor.get('run') and actor.get('agent'):
        filed=c.execute("""SELECT assertion_id FROM proposal_submission
             WHERE assertion_id IN (SELECT value FROM json_each(?)) AND recorded_at<=?
               AND json_extract(actor_json,'$.kind')='scheduled'
               AND json_extract(actor_json,'$.agent')=? AND json_extract(actor_json,'$.run')=?""",
               (json.dumps(claims),known,actor['agent'],actor['run'])).fetchall()
        if filed:bundle["alreadyFiledThisRun"]=[r[0] for r in filed]
    return {'status':value['status'],'kind':value['kind'],'judgmentSummary':bundle,**value}


def scheduled(path,value):
    """An optional read-side projection. Never change the original receipt."""
    try:
        actor=json.loads(os.environ.get("HOUSEBOT_KNOWLEDGE_ACTOR_CONTEXT","null"))
        if not isinstance(actor,dict) or actor.get('kind') not in ('paired','scheduled','owner-cli'):
            return value
        from claim_artifacts import grants
        granted=grants()
        if not granted:return value
        from contextlib import closing
        with closing(ledger.ro(path))as db:
            answer=attach(db,value,granted,actor)
            if (answer.get('kind')=='assertion' and answer.get('status')=='ok' and
                any(x.get('id')==answer.get('assertionId') and not x.get('correction')
                    for x in (answer.get('result')or[]))):
                from claim_companions import attach as partners
                partners(db,answer,granted,answer['asof'],answer['knownAt'])
            return answer
    except (sqlite3.Error,ValueError,KeyError,TypeError,AttributeError,IndexError,OverflowError):
        return value
