"""Recover an optical receipt from the same acquired image, never from a neighbor.

A sample-history address proves pixels and capture timing. A survey of that
very exposure can additionally prove its optical alignment. Keep the two
receipts distinct and leave the original decision and camera state intact.
"""
import json
import math
import sqlite3
import time
from contextlib import closing
from pathlib import Path


def same_frame(sample, original):
    if not isinstance(sample,dict) or not isinstance(original,dict):
        return False
    for v in (sample,original):
        if any(v.get(k) for k in ('annotated','derived','derivation','region','legacyArchiveInput')):
            return False
        if v.get('parentSha256') not in (None,v.get('sha256')):
            return False
    for key in ('source','observedAt','sha256','frameVersion','width','height','lensEpoch'):
        if not sample.get(key) or sample[key]!=original.get(key):
            return False
    for key in ('sourceFrameWidth','sourceFrameHeight','packetIdentity'):
        if sample.get(key)!=original.get(key):
            return False
    a=sample.get('captureClock') or sample.get('clock') or {}
    b=original.get('captureClock') or original.get('clock') or {}
    if a.get('transportEpoch') or b.get('transportEpoch'):
        fields=('transportEpoch','decoderEpoch','sourcePts','sourceTimebaseNumerator','sourceTimebaseDenominator')
        if not a.get('transportEpoch') or not a.get('decoderEpoch'):
            return False
    elif sample.get('packetIdentity') and a.get('streamEpoch'):
        fields=('streamEpoch','sequence','receivedUtcNs')
    else:
        return False
    if any(a.get(k) is None or a[k]!=b.get(k) or type(a[k])!=type(b.get(k)) for k in fields):
        return False
    return True


def select(sample, docs, allowed, through):
    import knowledge_ledger as ledger
    if (not sample.get('fromSampleArchive') or sample.get('decisionRayWitness') or
            sample.get('staticWorldProjection') or sample.get('rayAlignment') or
            sample.get('source') not in allowed or not math.isfinite(through)):
        return
    matches={}
    for ident,source_id,sha,raw,recorded in docs:
        if not (recorded<=through):
            continue
        result=json.loads(raw)
        if result.get('requestMode')!='current-stills' or result.get('status')!='model_hypothesis':
            continue
        frame=result['frame']
        if frame.get('referenceInputs') or frame.get('audioCoverage') or frame.get('requestedRange'):
            continue
        views=frame.get('views')or[]
        if not views or not {v.get('source')for v in views}<=allowed or not set(frame.get('sources')or[])<=allowed:
            continue
        if source_id!=frame.get('frameVersion') or ledger.digest(result)!=sha or ledger.digest(['local-scene-description',source_id,sha])!=ident:
            continue
        for i,v in enumerate(views):
            if not same_frame(sample,v):
                continue
            witness=v.get('decisionRayWitness')
            lens=v.get('lensContext')
            if not witness or not lens:
                continue
            alignment=witness.get('alignment') or {}
            if (alignment.get('source')!=sample['source'] or alignment.get('observedAt')!=sample['observedAt']
                or alignment.get('frameSha256')!=sample['sha256'] or alignment.get('lensEpoch')!=sample['lensEpoch']
                or not alignment.get('registrationSha256') or not alignment.get('registrationGeneration')
                or not witness.get('mapTransformSha256') or alignment.get('verifiedSameView') is not True
                or (alignment.get('sameViewEvidence')or{}).get('status')!='stable'
                or lens.get('phase')!='settled' or lens.get('epoch')!=sample['lensEpoch']
                or lens.get('cameraGeometryValid') is not True or lens.get('cameraGeometryAuthority')!='independent-camera-registration'
                or lens.get('registrationSha256')!=alignment['registrationSha256']
                or lens.get('cameraRegistrationGeneration')!=alignment['registrationGeneration']):
                continue
            if sample.get('registrationGeneration') not in (None,alignment['registrationGeneration']):
                return
            if sample.get('lensContext') and sample['lensContext']!=lens:
                return
            key=(witness['mapTransformSha256'],alignment['registrationGeneration'],alignment['registrationSha256'],
                 alignment.get('referenceSha256'))
            matches.setdefault(key,(v,ident,i))
    if len(matches)!=1:
        return
    v,ident,index=next(iter(matches.values()))
    return {**sample,'decisionRayWitness':v['decisionRayWitness'],'lensContext':v['lensContext'],
            'opticalReceipt':dict(evidenceId=ident,imageIndex=index,basis='Exact prior still, same full raster, frame clock and lens. Bearing only.')}


def bind(state,sample,allowed,known=None):
    if not sample.get('fromSampleArchive') or sample.get('decisionRayWitness') or sample.get('staticWorldProjection'):
        return sample
    try:
        import sensory_workspace as sw
        import knowledge_ledger as ledger
        config=sw.config()
        if Path(config['state']).resolve()!=Path(state).resolve():
            return sample
        at=ledger.stamp(sample['observedAt'])
        cutoff=ledger.stamp(known) if known is not None else time.time()
        if not math.isfinite(at) or at>cutoff:
            return sample
        with closing(ledger.ro(Path(config['knowledgeDb']))) as db:
            # An independent camera in the same survey can be slightly
            # later than this one. The exact frame match is checked below.
            rows=db.execute("""SELECT id,source_id,receipt_sha,metadata,recorded_at
                FROM evidence WHERE source_kind='local-scene-description'
                   AND observed_at>=? AND recorded_at<=? AND instr(metadata,?)>0
                ORDER BY recorded_at,id""",(at,cutoff,sample['sha256']))
            return select(sample,rows,set(allowed),cutoff) or sample
    except (KeyError,ValueError,TypeError,AttributeError,ImportError,OSError,sqlite3.Error,OverflowError):
        return sample
