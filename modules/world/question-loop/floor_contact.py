"""Conditional geometry for a whole, upright object on the measured floor.

Inputs are canonical decision_ray results. The caller binds a genuine whole-object
Box and supplies the two assumptions. Never changes a first hit or asserts contact.
No camera, model, clock, database, media, or pin reads. Only geometry is loaded.
"""
from itertools import product
import json
import hashlib
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

from camera_lens import DIM, project_display
from rectangle_bounds import _profile, _bearing_box, Unavailable
from scan_raycast import scan_frame
import scan_support
from spatial_query import map_transform, inside_polygon, rays
from world_region import broad_outer, calibration_padding


def _floor(state, th, mesh):
    # Reuse the exact structural binding used by scan_support. On an unambiguous
    # installation this can also be used with a retained ray and no active mesh.
    if mesh is None:
        root = Path(scan_support.__file__).with_name('scan-support')
        keys = [p.stem for p in root.glob('*.json')
                if json.loads(p.read_bytes()).get('mapTransformSha256') == th]
        if len(keys) != 1:
            raise Unavailable('explicit-scan-binding-required')
        mesh = dict(sha256=keys[0], mapTransformSha256=th)
    _, frame_hash = scan_frame(state, mesh, th)
    binding, proof = scan_support._binding(mesh['sha256'], th, frame_hash)
    if proof['status'] != 'verified' or 'structure' not in binding:
        raise Unavailable('structure-binding-unavailable')
    asset = binding['structure']
    doc = json.loads(scan_support._asset(state, asset, 'station-envelope-v1'))
    ground = doc['floor']
    if doc['coordinateFrame'] != 'station-display' or ground.get('status') != 'supported':
        raise Unavailable('unsupported-floor')
    p = np.asarray(doc['floorPolygon'], float)
    if p.ndim != 2 or len(p) < 3 or p.shape[1] != 3 or not np.isfinite(p).all():
        raise Unavailable('invalid-floor-polygon')
    mu = p.mean(0)
    _, s, vt = np.linalg.svd(p-mu, full_matrices=False)
    n = vt[-1] * np.sign(vt[-1, 1])
    if s[1] <= 0 or n[1] <= 0:
        raise Unavailable('degenerate-floor')
    o = -float(n @ mu)
    meta = dict(normal=n.tolist(), offset=o, method='least-squares plane of the registered floor polygon',
                sparseInliers=ground.get('sparseInliers'), medianResidual=ground.get('medianResidual'),
                vertexMaxResidual=float(np.max(np.abs(p@n+o))), structureSha256=asset['sha256'],
                mapTransformSha256=th, scanMeshSha256=mesh['sha256'], meshToStationSha256=frame_hash)
    return p, n, o, meta


def _source(ray):
    camera = ray['camera']
    return dict(rayEvidenceSha256=ray['rayEvidenceSha256'], region=ray['region'],
                **{k: camera[k] for k in ('source','decisionEvidenceId','frameSha256','observedAt',
                                          'width','height','registrationSha256','registrationGeneration',
                                          'lensEpoch','decisionImageIndex','decisionImageSha256') if k in camera})


def _enclosure(region, reg, B, C, n, offset):
    # A floor or upright-plane homography with positive denominator maps the
    # bearing cuboid into the convex hull of the eight projected vertices.
    bounds = _bearing_box({'region':region}, reg, False)
    q = np.array(list(product(*bounds)), float) @ np.asarray(reg['R_world_to_camera']) @ B
    if np.any(q@n >= 0) or C@n + offset <= 0:
        raise Unavailable('hypothesis-intersects-horizon')
    return C - q*((C@n + offset)/(q@n))[:,None]


def _peer(state, peer, th, B, xyz, section, primary):
    reg = _profile(state, peer, th, B)
    all_points = np.vstack((xyz, section))
    uv, valid = project_display(all_points, reg, B)
    Q = (all_points - reg['position_display']) @ B.T @ np.asarray(reg['R_world_to_camera']).T
    extra = broad_outer(Q, reg)
    pts = np.vstack((uv[valid], extra))
    pad = calibration_padding(reg.get('p90_reprojection_px'))
    crop = None
    if len(pts):
        crop = np.clip(np.r_[pts.min(0)-pad, pts.max(0)+pad],0,1).tolist()
    return dict(source=_source(peer), parentRegion=crop,
                centerNormalized=uv[1].tolist() if valid[1] else None,
                centerAlternativeUV=broad_outer(Q[1:2],reg).tolist(),
                baseline=float(np.linalg.norm(np.subtract(primary['originXYZ'], peer['originXYZ']))),
                projectedPoints=int(valid.sum()), inputPoints=len(xyz)+len(section),
                marginNormalized=pad.tolist(),
                interpretation='Expected search crop on the peer parent raster from a thin upright section. '
                               'Only a projection. Visibility, simultaneity and correspondence are unknown.')


def _solve(state, ray, peer, mesh):
    tr, B, th = map_transform(state)
    reg = _profile(state, ray, th, B)
    if not ray['camera'].get('decisionEvidenceId'):
        raise Unavailable('decision-binding-required')
    floor, N, o, meta = _floor(state, th, mesh)
    C = np.asarray(ray['originXYZ'])
    D = np.asarray(ray['centerDirectionXYZ'])
    left, top, right, bottom = ray['region']
    width = ray['camera']['width']
    # Require a single modeled branch over the region used by this proposal.
    # An unsupported box keeps its existing bearing and mesh measurements.
    _bearing_box(ray, reg, False)
    h = C@N + o
    H = D - N*(D@N)
    if h <= 0 or np.linalg.norm(H) <= 1e-12:
        raise Unavailable('no-upright-azimuth')
    H /= np.linalg.norm(H)
    S = np.cross(N, H)
    dx = ray['paddingNativePx'][0] / DIM[0]
    if not np.isfinite(dx) or dx < 0:
        raise Unavailable('unknown-horizontal-margin')

    def bearing(x, y):
        q, ok = rays([(x, y)], reg, B)
        if not ok[0]:
            raise Unavailable('outside-lens-support')
        return q[0]

    def row(y):
        # The object axis, camera, and center bearing are coplanar. The
        # projected vertical is curved on this lens. Solve x at the real y.
        def f(x):
            return float(bearing(x,y) @ S)
        a, b = left, right
        if f(a)*f(b) > 0:
            a, b = max(0.,left-dx), min(1.,right+dx)
            _bearing_box({'region':[a,top,b,bottom]},reg,False)
            if f(a)*f(b) > 0:
                raise Unavailable('upright-axis-outside-box-and-search-margin')
        x = brentq(f, a, b, xtol=1e-13)
        return x, bearing(x,y)

    xb, F = row(bottom)
    xt, T = row(top)
    if F@N >= 0 or min(F@H, D@H, T@H) <= 0:
        raise Unavailable('no-forward-floor-axis')
    contact = C - F*h/(F@N)
    if not inside_polygon(contact[0],contact[2],floor):
        raise Unavailable('contact-outside-measured-floor-polygon')
    # Horizontal range is constant on an upright axis. Unlike slant range,
    # this works for an oblique camera and a nonlevel Station basis.
    depth = (contact-C)@H
    depths = depth/np.array([F@H,D@H,T@H])
    xyz = C + np.array([F,D,T])*depths[:,None]
    heights = xyz@N + o
    if not 0 < heights[1] < heights[2]:
        raise Unavailable('upright-axis-order-conflict')
    expected = np.array([[xb,bottom],[(left+right)/2,(top+bottom)/2],[xt,top]])
    uv, ok = project_display(xyz,reg,B)
    residual = float(np.max(np.abs((uv-expected)*DIM)))
    # A numerical consistency check on the two projection functions, not a
    # confidence or correspondence test on the object.
    if not ok.all() or residual > 0.001 or np.max(np.abs((xyz-C)@S)) > 1e-7:
        raise Unavailable('axis-roundtrip-mismatch')
    # Enclose the whole measured bottom row at floor depth, independently of
    # the centered hypothesis. No assumption that the feet fill this strip.
    contacts = _enclosure([left,bottom,right,bottom],reg,B,C,N,o)
    section = _enclosure(ray['region'],reg,B,C,-H,float((C+depth*H)@H))
    overhang = max(0., left-xb, xb-right, left-xt, xt-right)
    center = xyz[1]
    footprint = dict(contactMinXYZ=contacts.min(0).tolist(), contactMaxXYZ=contacts.max(0).tolist(),
                     interpretation='Outer bounds for any ground contact on the observed bottom row. '
                                    'May extend beyond the floor polygon. Object footprint unknown.')
    uncertainty = dict(axisOverhangParentPx=float(overhang*width),
                       searchMarginParentPx=float(dx*width),
                       axisInsideBox=bool(overhang==0),
                       reprojectionResidualNativePx=residual,
                       verticalMidpointXYZ=((xyz[0]+xyz[2])/2).tolist(),
                       rangeOfCenter=float(depths[1]),
                       interpretation='Overhang beyond the horizontal box is explicit. Search padding is a heuristic. '
                                      'The center is the projected image center, not a measured physical centroid. '
                                      'Occlusion, truncation, tilt or a raised base can move it substantially.')
    result = dict(status='conditional', method='whole-box-upright-floor-contact-v1',
                  assumption='Whole object visible, standing upright on the mapped floor. Its vertical axis '
                             'crosses the box center and meets the top and bottom image rows at the object ends.',
                  coordinateFrame='station-display',units=tr['units'],source=_source(ray),plane=meta,
                  centerXYZ=center.tolist(),contactXYZ=xyz[0].tolist(),topXYZ=xyz[2].tolist(),
                  axisParentUV=expected.tolist(),footprint=footprint,uncertainty=uncertainty)
    if peer is not None:
        try:
            result['peer'] = _peer(state,peer,th,B,xyz,section,ray)
        except (KeyError,TypeError,ValueError,ArithmeticError,OSError,IndexError) as e:
            result['peer'] = dict(status='unavailable',reason=str(e) if isinstance(e,Unavailable) else 'peer-optics-unavailable')
    return result


def floor_contact(state,ray,*,full_box,standing_on_floor,peer=None,mesh=None):
    """Read-only, optional whole-box placement alongside any saved mesh hit."""
    if full_box is not True or standing_on_floor is not True:
        return dict(status='unavailable',reason='whole-box-and-floor-standing-assumptions-required')
    try:
        return _solve(Path(state),ray,peer,mesh)
    except (KeyError,TypeError,ValueError,ArithmeticError,OSError,IndexError,np.linalg.LinAlgError) as e:
        return dict(status='unavailable',reason=str(e) if isinstance(e,Unavailable) else 'exact-floor-or-optics-unavailable')


def empirical_support(state,ray,*,peer=None):
    """Conditional range of sparse landmarks strictly in the unpadded parent box.

    This is a depth alternative. No nearest-triangle, foreground, or identity
    interpretation. A lower median selects a recorded range even across a gap.
    """
    try:
        state = Path(state)
        tr,B,th = map_transform(state)
        reg = _profile(state,ray,th,B)
        if not ray['camera'].get('decisionEvidenceId'):
            raise Unavailable('decision-binding-required')
        _bearing_box(ray,reg,False)
        room = json.loads((state/'station-room.json').read_bytes())['room']
        points = np.asarray(room['points'],float)
        if (room.get('units') != tr['units'] or points.ndim != 2 or points.shape[1] != 3
                or not np.isfinite(points).all() or map_transform(state)[2] != th):
            raise Unavailable('station-points-unavailable-or-map-changed')
        # This numeric array is the same display-space source used by spatial_query.
        # Bind only its ordered coordinates, independent of changing occupancy data.
        ph = hashlib.sha256(points.astype('<f8',copy=False).tobytes(order='C')).hexdigest()
        uv,valid = project_display(points,reg,B)
        lo,hi = np.asarray(ray['region']).reshape(2,2)
        ids = np.flatnonzero(valid & ((uv>=lo)&(uv<=hi)).all(1))
        if not len(ids):
            raise Unavailable('no-landmark-in-parent-box')
        C,D = np.asarray(ray['originXYZ']),np.asarray(ray['centerDirectionXYZ'])
        ranges = np.linalg.norm(points[ids]-C,axis=1)
        order = np.argsort(ranges,kind='stable')
        ranges,ids = ranges[order],ids[order]
        n = len(ids)
        k = (n-1)//2
        t = float(ranges[k])
        center = C+t*D
        # Select actual order statistics. Keep the middle pair and largest
        # gap so a user can see sparse or discontinuous range support.
        gap = int(np.argmax(np.diff(ranges))) if n>1 else None
        result = dict(status='conditional',method='box-station-landmark-range-v1',
                      centerXYZ=center.tolist(),coordinateFrame='station-display',units=tr['units'],
                      source=_source(ray),mapTransformSha256=th,
                      assumption='The selected object is at the lower median slant range of old Station '
                                 'landmarks projecting inside this exact unpadded parent box.',
                      landmarks=dict(count=n,stationPointCount=len(points),orderedXYZFloat64LESha256=ph,
                                     stationFrame=room.get('coordinateFrame'),
                                     representativeIndex=int(ids[k]),representativeXYZ=points[ids[k]].tolist(),
                                     representativeUV=uv[ids[k]].tolist()),
                      uncertainty=dict(rangeOfCenter=t,fullRange=ranges[[0,-1]].tolist(),
                                       middleRanges=ranges[[k,n//2]].tolist(),
                                       middleHalfOuter=ranges[[(n-1)//4,n-1-(n-1)//4]].tolist(),
                                       largestGap=ranges[gap:gap+2].tolist() if gap is not None else None,
                                       interpretation='Provisional historical Station features may sample other objects, '
                                                      'walls or empty-looking gaps. Spread describes landmarks only. '
                                                      'No independent depth or current visibility established.'))
        if peer is not None:
            try:
                estimates = np.array([C+ranges[0]*D,center,C+ranges[-1]*D])
                result['peer'] = _peer(state,peer,th,B,estimates,points[ids],ray)
                result['peer']['interpretation'] = ('Search crop over projected historical landmarks and center-line '
                                                    'range samples. Visibility, timing and identity unknown.')
            except (KeyError,TypeError,ValueError,ArithmeticError,OSError,IndexError) as e:
                result['peer'] = dict(status='unavailable',reason=str(e) if isinstance(e,Unavailable) else 'peer-optics-unavailable')
        return result
    except (KeyError,TypeError,ValueError,ArithmeticError,OSError,IndexError,np.linalg.LinAlgError) as e:
        return dict(status='unavailable',reason=str(e) if isinstance(e,Unavailable) else 'exact-station-or-optics-unavailable')
