"""Summarize selected geometry on reads without turning a search area into a measurement."""
from pathlib import Path
import re
from hashlib import sha256
import json


def _hex(s):
    return isinstance(s,str) and re.fullmatch('[a-f0-9]{64}',s)


def _available(state,source,map_sha,reg_sha,epoch,generation):
    if not (isinstance(source,str) and re.fullmatch('[a-zA-Z0-9_-]{1,80}',source)
            and _hex(reg_sha) and _hex(map_sha) and epoch and generation):
        return None
    base=Path(state)/'calibration'
    for path in (base/(source+'-registration.json'),
                 base/'registration-history'/('source-'+source)/map_sha/(reg_sha+'.json')):
        try:
            raw=path.read_bytes()
            if sha256(raw).hexdigest()!=reg_sha:
                continue
            record=json.loads(raw)
            lens=record['lensCalibration']
            return (lens['validated'] is True and lens['epoch']==epoch
                    and record['registeredAt']==generation
                    and (lens.get('activationEvidence') or {}).get('source',source)==source)
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            continue
    return False


def surface_context(geometry):
    # Interpret only the immutable support already present on this revision.
    # An older placement must not inherit a later scan's evidence.
    if geometry.get('type')!='historical-scan-surface-point':
        return None
    support=geometry.get('scanContext') or {}
    face=support.get('firstFace')
    if face not in ('front','back','unknown'):
        return {'firstFace':'unrecorded','note':'No first-surface orientation was stored for this revision.'}
    result={key:support[key] for key in ('firstFace','crossingCount','groupCount','firstGroupHasBackFacing',
                           'fartherGroupHasFrontFacing','nearSupportedBoundaryIds') if key in support}
    result['note']={
        'back':'The first scanned face points away from the camera. It may be the reverse side of a surface.',
        'front':'The first scanned face points toward the camera. Its identity and present visibility remain unknown.',
        'unknown':'The first scanned face has no reliable orientation for this viewpoint.'
    }[face]
    if support.get('fartherGroupHasFrontFacing'):
        result['note']+=' A farther group contains a camera-facing surface.'
    result['objectDepthVerified']=False
    return result


def placement_evidence(state,value,cache):
    """Profile availability is current. It never upgrades a historical point to live depth."""
    g=value.get('geometry') or {}
    basis={'conditional-floor-contact':'whole-object floor-contact estimate',
           'conditional-scan-observer':'range of features actually recorded by the nearest supporting scan camera',
           'conditional-scan-landmarks':'historical landmark range under the image box',
           'projected-search-sphere':'requested search area',
           'ray-depth-region-candidate':'candidate depth interval',
           'historical-scan-surface-point':'first historical surface',
           'measured-map-anchor':'historical map anchor',
           'conditional-triangulated-point':'conditional on matching points'}.get(g.get('type'),'unspecified')
    out={'basis':basis}
    surface=surface_context(g)
    if surface:out['historicalSurface']=surface
    if g.get('radius') is not None:
        out['regionRadius']=g['radius']
    refs=value.get('decisionEvidenceIds') or []
    if refs:out['decisionCount']=len(set(refs))
    views=g.get('views') or []
    if not views:return out
    parents=set()
    cameras=set()
    missing=set()
    verified=unidentified=0
    for v in views:
        src=v.get('source')
        if not isinstance(src,str):continue
        cameras.add(src)
        image=v.get('parentSha256') or v.get('frameSha256')
        if _hex(image):parents.add((src,image))
        key=(src,value.get('mapTransformSha256'),v.get('registrationSha256'),v.get('lensEpoch'),v.get('registrationGeneration'))
        if not all(isinstance(z,(str,int)) for z in key):
            unidentified+=1
            continue
        if key not in cache:cache[key]=_available(state,*key)
        if cache[key] is True:verified+=1
        elif cache[key] is None:unidentified+=1
        else:missing.add(src)
    out.update(cameras=len(cameras),geometryViews=len(views),
               distinctParentImages=len(parents),viewsWithExactProfileNow=verified)
    if missing:out['missingProfileSources']=sorted(missing)
    if unidentified:out['unidentifiedProfiles']=unidentified
    return out
