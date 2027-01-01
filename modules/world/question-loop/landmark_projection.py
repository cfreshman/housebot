"""Read-only comparison of verified saved image rectangles and existing scan landmarks.

The caller supplies complete authorized numeric rays. No detector, acquisition,
identity resolution, pin selection, live camera access, or knowledge writes.
"""
from fractions import Fraction as Q
from pathlib import Path
import hashlib
import itertools
import json
import numpy as np

from camera_lens import DIM, camera_points_to_uv
from rectangle_bounds import _bearing_box, _profile, Unavailable
from scan_raycast import scan_frame
from scan_support import _asset, _binding
from spatial_query import map_transform


def _verified_landmarks(state, mesh, th):
    _, frame_hash = scan_frame(state, mesh, th)
    binding, status = _binding(mesh['sha256'], th, frame_hash)
    if status.get('status') != 'verified':
        raise Unavailable('unverified landmark binding')
    raw = _asset(state, binding['structure'], 'station-envelope-v1')
    doc = json.loads(raw)
    if doc.get('coordinateFrame') != 'station-display':
        raise Unavailable('landmark coordinate mismatch')
    return doc, hashlib.sha256(raw).hexdigest()


def _reference_cameras(state,mesh,th,structure_hash):
    """Optional pose index for the same scan and exact measured contours."""
    try:
        path=Path(__file__).with_name('scan-landmark-poses')/(mesh['sha256']+'.json')
        link=json.loads(path.read_bytes())
        _,frame_hash=scan_frame(state,mesh,th)
        if (link['schema']!=1 or link['meshSha256']!=mesh['sha256']
                or link['mapTransformSha256']!=th or link['meshToStationSha256']!=frame_hash
                or link['structureSha256']!=structure_hash):
            return {},None
        raw=_asset(state,link['poses'],'station-camera-poses-v1')
        entries=json.loads(raw)
        poses={r['name']:np.asarray(r['position_display'],float) for r in entries}
        if len(poses)!=len(entries):return {},None
        return poses,hashlib.sha256(raw).hexdigest()
    except (OSError,KeyError,ValueError,TypeError,AttributeError):
        return {},None


def _plane_sides(item,origins,poses,pose_hash):
    """Relative sides of a stored planar outline. No inferred front from winding."""
    if item.get('status')!='verified-planar-candidate':return None
    points=np.asarray(item['outline'],float)[:,:3]
    rel=points-points[0]
    extent=np.linalg.norm(rel,axis=1)
    span=float(extent.max())
    if not np.isfinite(span) or span<=0:return None
    cross=np.cross(rel[extent.argmax()],rel)
    areas=np.linalg.norm(cross,axis=1)
    tol=np.sqrt(np.finfo(float).eps)*span
    if areas.max()<=tol*span:return None
    normal=cross[areas.argmax()]/areas.max()
    if np.abs(rel@normal).max()>tol:return None
    # Do not characterize a near-plane viewpoint more finely than the recorded fit.
    scatter=(item.get('planeEvidence') or {}).get('medianResidual')
    if type(scatter) not in (float,int) or not np.isfinite(scatter) or scatter<0:return None
    margin=max(tol,scatter)
    def offsets(xs):
        X=np.asarray(xs,float)
        if X.ndim!=2 or X.shape[1]!=3 or not np.isfinite(X).all():raise ValueError('pose')
        return (X-points[0])@normal
    d=offsets(origins)
    result={'observerPlaneDistances':abs(d).tolist(),'fitMedianResidual':scatter,
            'observerSides':('opposite' if min(d)<-margin and max(d)>margin else
                             'same' if len(d)>1 and np.all(abs(d)>margin) else 'indeterminate'),
            'referenceSide':'unavailable',
            'note':'Opposite observers cannot both see the same face of an unchanged opaque planar object. Side alone does not identify a face, object or obstruction.'}
    try:
        evidence=item['identityEvidence']
        fit={v['name'] for v in evidence['fitViews']}
        held={v['name'] for v in evidence['heldoutViews']}
        if not fit or not held or fit&held or not pose_hash:return result
        if ({r['name'] for r in item['reprojection'] if not r['holdout']}!=fit or
                {r['name'] for r in item['reprojection'] if r['holdout']}!=held):return result
        refs=offsets([poses[n] for n in sorted(fit|held)])
        result.update(referencePoseSha256=pose_hash,fitCameraCount=len(fit),heldOutCameraCount=len(held))
        if not (min(refs)>margin or max(refs)<-margin):
            result['referenceSide']='indeterminate'
            return result
        result['referenceSide']='unanimous'
        result['relativeToReferenceCameras']=[
            'indeterminate' if abs(x)<=margin else 'same-side' if x*refs[0]>0 else 'opposite-side' for x in d]
    except (KeyError,TypeError,ValueError):
        pass
    return result


def _inside(xy, contour):
    # Ideal perspective rays form a straight-edged polygon in tangent space.
    x, y = xy
    inside = False
    for (l,t), (r,b) in zip(contour,np.roll(contour,-1,axis=0)):
        if (t>y)!=(b>y) and x < l+(r-l)*(y-t)/(b-t):
            inside = not inside
    return inside


def _angular_intervals(box):
    x, y, z = box
    if z[0] <= 0:
        raise Unavailable('nonpositive bearing envelope')
    return [(min(a/b for a,b in itertools.product(axis,z)),
             max(a/b for a,b in itertools.product(axis,z))) for axis in (x,y)]


def _contour_support(points, reg, basis, tangent):
    """Compare whole continuous rectangles and convex hulls with no sampled absence test."""
    B=[tuple(map(Q,row)) for row in basis]
    R=[tuple(map(Q,row)) for row in reg['R_world_to_camera']]
    C=tuple(map(Q,reg['position_display']))
    def camera(point):
        v=[Q(float(a))-b for a,b in zip(point,C)]
        w=[sum(a*b for a,b in zip(row,v)) for row in B]
        return [sum(a*b for a,b in zip(row,w)) for row in R]
    vertices=[camera(p) for p in points]
    depths=[p[2] for p in vertices]
    if max(depths) <= 0:
        return 'behind-camera'
    if min(depths) <= 0:
        return 'indeterminate-across-camera-plane'
    # On a positive-depth convex hull, each linear-fractional extremum is
    # attained at a vertex. Bounding by the hull also covers concave outlines.
    disjoint=[]
    for k,(lo,hi) in enumerate(tangent):
        ratios=[p[k]/p[2] for p in vertices]
        if max(ratios) < lo or min(ratios) > hi:
            disjoint.append(('horizontal','vertical')[k])
    return 'separated-on-'+'-and-'.join(disjoint) if disjoint else 'not-separated'


def _interval(values):
    return [float(np.min(values)),float(np.max(values))] if len(values) else None


def _surface_extent(points, origins):
    if len(points)==0:
        return {'sampleCount':0}
    return {'sampleCount':len(points),'sampleBoundsXYZ':[points.min(0).tolist(),points.max(0).tolist()],
            'sampleRangesByInput':[_interval(np.linalg.norm(points-C,axis=1)) for C in origins]}


def _project(landmark, key, kind, rays, regs, domains, basis):
    points=np.asarray(landmark[key],float)[:,:3]
    if not len(points) or not np.isfinite(points).all():
        raise Unavailable('landmark support unavailable')
    out={'landmarkId':landmark['id'],'recordedStatus':landmark.get('status'),
         'representation':kind,'supportCount':len(points),'views':[]}
    origins=[]
    common=np.ones(len(points),bool);padded=common.copy()
    for ray,reg,(raw_domain,expanded_domain) in zip(rays,regs,domains):
        C=np.asarray(reg['position_display'])
        origins.append(C)
        M=basis.T@np.asarray(reg['R_world_to_camera']).T
        q=(points-C)@M
        uv,ok=camera_points_to_uv(q,reg)
        lo,hi=np.asarray(ray['region']).reshape(2,2)
        margin=np.asarray(ray['paddingNativePx'])/DIM
        selected=ok&((uv>=lo)&(uv<=hi)).all(1)
        possible=ok&((uv>=lo-margin)&(uv<=hi+margin)).all(1)
        # An inverse pixel can be nonunique at a wide-angle edge. Check
        # membership against the full mapped interval without selecting one.
        if not reg.get('opticalModel')and 3*reg.get('stretch',0)>1:
            from edge_geometry import possible as belongs
            selected=belongs(q,reg,ray['region'],np.zeros(2),DIM)
            possible=belongs(q,reg,ray['region'],margin,DIM)
            ok=belongs(q,reg,[0.,0.,1.,1.],np.zeros(2),DIM)
        view={'source':ray['source'],'projectedSupportCount':int(ok.sum()),
              'insideCount':int(selected.sum()),'insideWithPaddingCount':int(possible.sum())}
        if kind=='retained-surface-centers':
            common &= selected
            padded &= possible
            view['rangeOfRetainedSamplesInside']=_interval(np.linalg.norm(points[selected]-C,axis=1))
        else:
            view['rectangleSupport']=_contour_support(points,reg,basis,raw_domain)
            view['paddedSupport']=_contour_support(points,reg,basis,expanded_domain)
            if (q[:,2]>0).all():
                d=np.asarray(ray['centerDirectionXYZ'])@M
                if d[2]>0:
                    view['centerRayInsideProjectedContour']=_inside(d[:2]/d[2],q[:,:2]/q[:,2:])
                if view['paddedSupport']=='not-separated':
                    # All convex combinations lie inside this range enclosure.
                    axis=np.asarray(ray['centerDirectionXYZ'],float)
                    axis/=np.linalg.norm(axis)
                    view['conditionalHullRange']=[float(max(0.,np.min((points-C)@axis))),
                                                 float(np.max(np.linalg.norm(points-C,axis=1)))]
        out['views'].append(view)
    if kind=='retained-surface-centers':
        out['inAllRectangles']=_surface_extent(points[common],origins)
        out['inAllWithPadding']=_surface_extent(points[padded],origins)
        out['meaning']='Only stored sample centers. Missing or sparse samples cannot exclude a surface.'
    else:
        out['meaning']='Counts refer to vertices only. Only whole-hull separation rules out a common projected direction under the model. Range assumes a point on the historical hull.'
    return out


def compare_landmarks(state,mesh,rays,allowed_sources):
    """Group inputs only as a conditional comparison. The caller chooses no landmark ID."""
    if not rays or any(r.get('source') not in allowed_sources for r in rays):
        raise ValueError('authorized stored rays required')
    result={'schema':1,'observationCount':len(rays),'cameraCount':len({r['source'] for r in rays}),
            'identityVerified':False,'visibilityVerified':False,'synchronizedExposureVerified':False,
            'note':'The comparisons assume the recorded poses, optics and historical map. Overlap, repeated views and shared labels do not identify an object. Occlusion and change remain possible.'}
    try:
        tr,B,th=map_transform(state)
        doc,asset_hash=_verified_landmarks(state,mesh,th)
        result.update(units=tr['units'],mapTransformSha256=th,structureSha256=asset_hash)
        profiles=[];domains=[];inputs=[]
        for ray in rays:
            c=ray['camera']
            row={'source':ray['source'],'frameSha256':c['frameSha256'],'observedAt':c['observedAt'],
                 'decisionEvidenceId':c.get('decisionEvidenceId'),'registrationSha256':c['registrationSha256']}
            inputs.append(row)
            try:
                reg=_profile(state,ray,th,B)
                row['registration']='exact-retained'
                domain=tuple(_angular_intervals(_bearing_box(ray,reg,pad,all_branches=True)) for pad in (False,True))
                if not reg.get('opticalModel')and 3*reg.get('stretch',0)>1:
                    try:_bearing_box(ray,reg,True)
                    except Unavailable:row['multipleImageBranchesPossible']=True
                profiles.append(reg);domains.append(domain)
            except Unavailable as exc:
                row['unavailableReason']=str(exc)
        result['observations']=inputs
        result['distinctParents']=len({(r['source'],r['frameSha256']) for r in inputs})
        if len(profiles)!=len(rays):
            return dict(result,status='indeterminate',reason='incomplete exact optical support')
        landmarks=[]
        for item in doc.get('objects',[]):
            if item.get('coordinateFrame')!='station-display':continue
            if item.get('surfacePoints'):
                landmarks.append((item,'surfacePoints','retained-surface-centers'))
            if item.get('outline'):
                landmarks.append((item,'outline','measured-outline'))
        for item in doc.get('portals',[]):
            if item.get('corners'):
                landmarks.append((item,'corners','measured-portal-outline'))
        checks=[_project(o,key,kind,rays,profiles,domains,B) for o,key,kind in landmarks]
        poses,pose_hash=_reference_cameras(state,mesh,th,asset_hash)
        for (item,_,kind),check in zip(landmarks,checks):
            if kind!='measured-outline':continue
            sides=_plane_sides(item,[reg['position_display'] for reg in profiles],poses,pose_hash)
            if sides is not None:check['planeSides']=sides
        if map_transform(state)[2]!=th:raise Unavailable('display map changed')
        return dict(result,status='conditional-comparison',landmarks=checks)
    except (OSError,KeyError,ValueError,ArithmeticError,IndexError,TypeError,AttributeError):
        return dict(result,status='indeterminate',reason='geometry or binding unavailable')


def compact_comparison(result):
    """Keep support by camera. A match to an outline is only geometry."""
    out={k:result[k] for k in ('status','reason','structureSha256','distinctParents') if k in result}
    if result.get('status')!='conditional-comparison':
        out['issues']=[{'source':v['source'],'reason':v['unavailableReason']}
                       for v in result.get('observations',[]) if v.get('unavailableReason')]
        return out
    out['note']='Conditional on historical geometry. Contours can overlap a crop without any vertex inside. Counts apply only to retained surface samples. Identity, current visibility and physical depth remain unverified.'
    folded=[v['source']for v in result.get('observations',[])if v.get('multipleImageBranchesPossible')]
    if folded:out['edgeAmbiguity']=dict(sources=folded,meaning='All possible pixel branches included. One direction can occupy more than one image location.')
    checks=[]
    for item in result['landmarks']:
        row={k:item[k] for k in ('landmarkId','recordedStatus','representation')}
        if 'planeSides' in item:row['planeSides']=item['planeSides']
        if item['representation']=='retained-surface-centers':
            row.update(retained=item['supportCount'],insideAll=item['inAllRectangles'],
                       insideAllWithPadding=item['inAllWithPadding']['sampleCount'])
        else:
            row['views']=[{k:v[k] for k in ('source','paddedSupport','centerRayInsideProjectedContour','conditionalHullRange') if k in v} for v in item['views']]
        checks.append(row)
    out['landmarks']=checks
    return out
