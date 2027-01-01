"""Diagnostic metadata for the crossings of one ray through an open historical mesh.

No winding-based facing, alternate hit selection, sensor access or object identification.
"""
import hashlib
import json
import math
from pathlib import Path
import struct

import numpy as np


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _asset(root, entry, expected_format):
    if entry.get('format') != expected_format:
        raise ValueError('unsupported evidence format')
    root = Path(root).resolve()
    path = (root / entry['path']).resolve()
    if not path.is_relative_to(root):
        raise ValueError('unexpected evidence path')
    raw = path.read_bytes()
    if _digest(raw) != entry['sha256']:
        raise ValueError('evidence digest mismatch')
    return raw


def _binding(mesh_hash, map_hash, frame_hash):
    path = Path(__file__).with_name('scan-support') / (mesh_hash + '.json')
    try:
        raw = path.read_bytes()
        config = json.loads(raw)
        if (config['schema'] != 1 or config['meshSha256'] != mesh_hash
                or config['mapTransformSha256'] != map_hash
                or config['meshToStationSha256'] != frame_hash):
            return {}, {'status': 'revision-mismatch'}
        return config, {'status': 'verified', 'sha256': _digest(raw)}
    except FileNotFoundError:
        return {}, {'status': 'no-binding'}
    except (OSError, ValueError, TypeError, KeyError):
        return {}, {'status': 'unverified'}


def _load_normals(mesh_path, entry, nv, nf):
    """The existing compact orientation file is ordered by vertex and triangle ID."""
    if not entry:
        return None, {'status': 'unavailable'}
    try:
        raw = _asset(Path(mesh_path).parent, entry, 'camera-oriented-snorm8-v1')
        ng, nvertex, nface = struct.unpack_from('<III', raw)
        # 3 uint32 counts, three sampled Gaussian positions, then signed-byte normals.
        pos = 12 + 36 + 3 * ng
        if nv != nvertex or nf != nface or len(raw) != pos + 3 * nv + nf:
            raise ValueError('orientation layout mismatch')
        normals = np.frombuffer(raw, 'i1', nv * 3, pos).reshape(nv, 3)
        flags = np.frombuffer(raw, 'u1', nf, pos + 3 * nv)
        return (normals, flags), {'status': 'verified', 'sha256': entry['sha256']}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, struct.error):
        return None, {'status': 'unverified'}


def _facing(orientation, face, vertices, weights, direction_to_camera):
    if orientation is None or orientation[1][face] != 1:
        return 'unknown', None
    ns = orientation[0][vertices].astype(float) / 127.
    # The maximum component-wise rounding error is half a signed-byte step.
    eps = math.sqrt(3) / (2 * 127)
    s = ns @ direction_to_camera
    if not (np.all(s > eps) or np.all(s < -eps)):
        return 'unknown', None
    n = weights @ ns
    cosine = np.clip(n @ direction_to_camera / np.linalg.norm(n), -1., 1.)
    return ('front' if cosine > 0 else 'back'), float(cosine)


def _depth_groups(hits):
    """Group overlapping local supports while retaining every raw crossing.

    The support radius reaches the farthest corner of this hit triangle. It is
    a local scale for reporting separation, not a measurement error or wall thickness.
    """
    groups = []
    for index in sorted(range(len(hits)), key=lambda i: hits[i]['distance'] - hits[i]['radius']):
        h = hits[index]
        lo, hi = h['distance'] - h['radius'], h['distance'] + h['radius']
        if not groups or lo > groups[-1]['end']:
            groups.append({'end': hi, 'indices': []})
        groups[-1]['indices'].append(index)
        groups[-1]['end'] = max(hi, groups[-1]['end'])
    layers = []
    for j, g in enumerate(groups):
        indices = sorted(g['indices'])
        first, last = indices[0], indices[-1]
        counts = {'front': 0, 'back': 0, 'unknown': 0}
        for i in indices:
            h = hits[i]
            h['group'] = j
            counts[h['side']] += 1
            if i == 0:
                h['spacing'] = 'first'
            else:
                prev = hits[i-1]
                gap = h['distance'] - prev['distance']
                h['spacing'] = ('coincident' if gap == 0 else
                                'near' if gap <= min(h['radius'], prev['radius']) else
                                'overlapping-support' if prev['group'] == j else 'separated')
        span = [hits[first]['distance'], hits[last]['distance']]
        layers.append({'range': span, 'count': len(indices), 'facing': counts,
                       'gapFromPrevious': span[0]-layers[-1]['range'][1] if layers else None})
    return layers


def _bounded_plane(corners, origin, direction):
    """Intersect the finite measured outline in its fitted plane; no infinite extensions."""
    p = np.asarray(corners, dtype=float)
    if p.ndim != 2 or p.shape[1] != 3 or len(p) < 3 or not np.isfinite(p).all():
        return None
    center = p.mean(axis=0)
    _, scale, axes = np.linalg.svd(p-center, full_matrices=False)
    if scale[1] <= np.finfo(float).eps * scale[0]:
        return None
    n = axes[2]
    denom = float(direction @ n)
    if abs(denom) <= np.finfo(float).eps:
        return None
    t = float((center-origin) @ n / denom)
    if not (math.isfinite(t) and t > 0):
        return None
    # Contour in plane, with the intersection translated to (0, 0).
    xy = (p - (origin + t*direction)) @ axes[:2].T
    inside = False
    for (x0,y0), (x1,y1) in zip(xy,np.roll(xy,-1,axis=0)):
        if (y0 > 0) != (y1 > 0) and x0 - y0 * (x1-x0)/(y1-y0) > 0:
            inside = not inside
    return (t, abs(denom)) if inside else None


def _structures(state, entry, origin, direction, first):
    if not entry:
        return {'status': 'unavailable'}
    try:
        doc = json.loads(_asset(state, entry, 'station-envelope-v1'))
        if doc.get('coordinateFrame') != 'station-display':
            raise ValueError('unexpected structural coordinate frame')
        candidates = []
        for w in doc.get('walls', []):
            candidates.append((w['id'], w.get('status'), (w.get('support') or {}).get('medianPlaneResidual'),
                               [w[k] for k in ('floorA','floorB','ceilingB','ceilingA')]))
        for name in ('floor', 'ceiling'):
            s = doc.get(name) or {}
            if doc.get(name+'Polygon'):
                candidates.append((name,s.get('status'),s.get('medianResidual'),doc[name+'Polygon']))
        surfaces = []
        for key, status, residual, corners in candidates:
            crossing = _bounded_plane(corners, origin, direction)
            if crossing is None:
                continue
            t, cos = crossing
            if first is None:
                # No measured triangle to compare. A projected boundary is never a hit.
                surfaces.append({'id':key,'status':status,'distance':t})
                continue
            delta = first['distance'] - t
            perp = abs(delta) * cos
            measured = type(residual) in (int,float) and math.isfinite(residual) and residual>=0
            surfaces.append({'id':key,'status':status,'distance':t,
                             'perpendicularFirstHitOffset':perp,
                             'cameraAndFirstOnOppositeSides':delta > 0,
                             'firstWithinLocalTriangleRadius':perp <= first['radius'],
                             'fitMedianResidual':residual if measured else None,
                             'firstWithinFitMedian':perp<=residual if measured else None})
        return {'status':'verified','sha256':entry['sha256'],
                'boundedCrossings': sorted(surfaces,key=lambda x:x['distance'])}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, np.linalg.LinAlgError):
        return {'status':'unverified'}


def summarize_miss(state, mesh, map_hash, frame_hash, origin, direction):
    config,binding=_binding(mesh['sha256'],map_hash,frame_hash)
    return {'schema':1,'crossingCount':0,'groups':[],'groupCount':0,'crossings':[],
            'binding':binding,'structure':_structures(state,config.get('structure'),origin,direction,None),
            'interpretation':'No measured mesh hit. Bounded plane crossings describe the historical architectural model only. They do not establish material, contact, attachment or an alternate object depth.'}


def summarize(state, mesh, map_hash, frame_hash, frame, station, faces, origin, direction, crossings):
    """Input rows from the same two-sided pass, with the original first hit refined."""
    config, binding = _binding(mesh['sha256'], map_hash, frame_hash)
    orientation, provenance = _load_normals(mesh['path'],config.get('orientation'),len(station),len(faces))
    # Transform the unit sight line back into the verified normal asset's coordinates.
    eye = -(direction @ frame[:3,:3])
    eye /= np.linalg.norm(eye)
    hits = []
    for distance, index, weights in crossings:
        vertices = faces[index]
        side, cosine = _facing(orientation,index,vertices,np.asarray(weights),eye)
        point = origin + distance*direction
        radius = float(np.linalg.norm(station[vertices] - point, axis=1).max())
        hits.append({'distance':distance,'triangleIndex':index,'radius':radius,'side':side,'cosine':cosine})
    groups = _depth_groups(hits)
    structures = _structures(state,config.get('structure'),origin,direction,hits[0])
    boundaries = [p['id'] for p in structures.get('boundedCrossings',[])
                  if p['status']=='supported' and (p['firstWithinFitMedian'] or p['firstWithinLocalTriangleRadius'])]
    return {'schema':1,'binding':binding,'orientation':provenance,'structure':structures,
            'crossingCount':len(hits),'groupCount':len(groups),'groups':groups,
            'firstGroupHasBackFacing':groups[0]['facing']['back']>0,
            'fartherGroupHasFrontFacing':any(g['facing']['front'] for g in groups[1:]),
            'nearSupportedBoundaryIds':boundaries,
            'columns':['triangleIndex','rayDistance','facing','signedCosine','groupIndex','spacing','triangleRadius'],
            'crossings':[[h['triangleIndex'],h['distance'],h['side'],h['cosine'],h['group'],h['spacing'],h['radius']] for h in hits],
            'interpretation':'Original two-sided hit retained. Positive faces this camera. Unknown has no reliable side. Near spacing is within both triangle radii. Groups join overlapping local supports. Crossings need not be distinct objects. No alternate depth or visibility is inferred.'}
