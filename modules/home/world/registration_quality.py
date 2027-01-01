"""Bounded numerical audit of the existing fixed-intrinsic solver. No authority writes."""
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re

import numpy as np


PREFIX = 'housebot-quality-v1 '
METRICS = ('registered_points', 'trainingCoverageCells', 'trainingMedianReprojectionPx',
           'heldoutMatches', 'heldout', 'heldoutCoverageCells', 'heldoutSupportThresholdPx',
           'median_reprojection_px', 'p90_reprojection_px', 'heldoutBeforePnP')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, separators=(',', ':'), allow_nan=False).encode()


def normalized_pixels(uv, size):
    return np.asarray(uv, float).reshape(-1, 2) / np.asarray(size, float)


def cells(uv):
    """Row-major image coverage. Preserve continuous UV separately for the border."""
    xy=np.clip(np.floor(uv*4).astype(int),0,3)
    return np.bincount(xy[:,1]*4+xy[:,0],minlength=16).reshape(4,4).tolist()


def finite(x):
    return float(x) if math.isfinite(x) else None


def rows(ids, uv, fit, test, scored):
    """Keep the solver's actual split, consensus and score flags. No fitted XYZ saved."""
    roles = np.full(len(ids), 'unscored', dtype=object)
    if scored is None:
        return [[int(i), float(x), float(y), bool(i % 5 == 0), False, 'unscored',
                 None, None, None] for i, (x, y) in zip(ids, uv)]
    q, y, focal, good = scored
    roles[:] = 'excluded-by-ransac'
    roles[fit] = 'fitted'
    roles[test] = 'outside-heldout-threshold'
    roles[test[good]] = 'heldout-supported'
    delta = (q[:, :2] / np.maximum(q[:, 2, None], 1e-8) - y) * focal
    ref = np.column_stack((y, np.ones(len(y))))
    angle = np.degrees(np.arctan2(np.linalg.norm(np.cross(q, ref), axis=1),
                                  np.einsum('ij,ij->i', q, ref)))
    result = []
    used = set(map(int, fit))
    for j, (i, (u, v)) in enumerate(zip(ids, uv)):
        role = roles[j]
        if not np.isfinite(q[j]).all() or not np.isfinite(delta[j]).all():
            role = 'nonfinite-residual'
        elif q[j, 2] <= 0:
            role = 'nonpositive-depth'
        valid = role not in ('nonpositive-depth', 'nonfinite-residual')
        error = [finite(delta[j, 0]), finite(delta[j, 1]), finite(angle[j])] if valid else [None]*3
        result.append([int(i),float(u),float(v),bool(i % 5 == 0),j in used,role,*error])
    return result


def emit(stage, solver, transform, prior, map_ids, map_xyz, size, input_size, counts,
         ids, uv, fit=None, test=None, scored=None):
    """Used only by the controller's captured subprocess. Pass no media or descriptors."""
    digest = hashlib.sha256()
    for arr in (map_ids, map_xyz):
        digest.update(encode([str(arr.dtype), arr.shape]))
        digest.update(memoryview(np.ascontiguousarray(arr)).cast('B'))
    points=normalized_pixels(uv,size)
    report = dict(stage=stage, solverSha256=sha(Path(solver).read_bytes()),
                  qualityCodeSha256=sha(Path(__file__).read_bytes()),
                  mapTransformSha256=sha(transform), priorRegistrationSha256=sha(prior),
                  landmarkIndexSha256=digest.hexdigest(),
                  registrationRaster=list(size), inputRaster=list(input_size),
                  screening=counts, uniqueCandidateGridYX=cells(points),
                  split='landmarkId % 5 == 0 held out before PnP',
                  columns=['landmarkId','u','v','heldOutByRule','usedInRefinement','outcome',
                           'dxFocalPx','dyFocalPx','bearingErrorDegrees'],
                  points=rows(ids,points,fit,test,scored))
    print(PREFIX+encode(report).decode(),flush=True)


def unpack(stdout, prior, proposal):
    line=next((s[len(PREFIX):] for s in stdout.splitlines() if s.startswith(PREFIX)),None)
    if line is None:
        return None
    detail=json.loads(line)
    if detail['priorRegistrationSha256']!=sha(prior):
        raise ValueError('quality prior mismatch')
    screening=detail['screening']
    points=detail['points']
    if (len(points)!=screening['uniqueCandidates']
            or len({row[0] for row in points})!=len(points)
            or sum(map(sum,detail['uniqueCandidateGridYX']))!=len(points)
            or screening['rawMatches']!=sum(screening[k] for k in
                 ('noDistinctNeighbor','ratioRejected','duplicateLandmark','uniqueCandidates'))):
        raise ValueError('quality screening mismatch')
    if proposal:
        if (sum(row[4] for row in points)!=proposal['registered_points']
                or sum(row[3] for row in points)!=proposal['heldoutMatches']
                or sum(row[5]=='heldout-supported' for row in points)!=proposal['heldout']):
            raise ValueError('quality count mismatch')
    return detail


def summary(proposal):
    if not proposal:
        return None
    pose=[proposal['R_world_to_camera'],proposal['t_world_to_camera']]
    return {'candidateContentSha256':sha(encode(proposal)), 'poseSha256':sha(encode(pose)),
            'fixedIntrinsics':{k:proposal[k] for k in ('f','k','stretch','cx','cy')},
            'metrics':{k:proposal[k] for k in METRICS if k in proposal}}


def store(root, source, meta, epoch, prior_digest, proposal, detail, reason, published=None):
    """Rotate two accepted reference slots and the latest rejection for each source."""
    if not re.fullmatch('[A-Za-z0-9_-]{1,80}',source):
        raise ValueError('camera source')
    receipt=None
    slot='rejected'
    if published is not None:
        current=json.loads(published)
        lens=current['lensCalibration']
        activation=lens['activationEvidence']
        if (activation['source']!=source or activation['frameSha256']!=meta['sha256']
                or lens['epoch']!=epoch['epoch']
                or any(current[k]!=v for k,v in proposal.items())):
            raise ValueError('quality registration mismatch')
        keys=[f'{source}-independent-reference-{i}.jpg' for i in (0,1)]
        slot='promoted-'+str(keys.index(current['keyframe']))
        receipt={'sha256':sha(published),'generation':current['registeredAt'],
                 'mountRevision':lens['mountRevision']}
    payload=dict(schema=1,source=source,at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 frameSha256=meta['sha256'],frameObservedAt=meta['observedAt'],
                 priorRegistrationSha256=prior_digest,
                 lensEpoch=epoch['epoch'],requestedMode=epoch.get('requestedMode'),
                 readbackMode=epoch.get('readbackMode'), outcome=reason,
                 publishedRegistration=receipt,candidate=summary(proposal),quality=detail)
    body=encode(payload)
    folder=Path(root)/'calibration'/'correspondence-quality'/('source-'+source)
    folder.mkdir(parents=True,exist_ok=True)
    destination=folder/(slot+'.json')
    tmp=folder/(slot+'.tmp')
    # The camera controller holds one exclusive process lock and one candidate slot.
    try:
        with tmp.open('wb') as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,destination)
    finally:
        tmp.unlink(missing_ok=True)
    return destination
