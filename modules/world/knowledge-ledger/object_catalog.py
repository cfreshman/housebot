"""Calibrated placement of agent-selected Box observations, without recapture."""
from pathlib import Path
import sys


def _pair(state,rays,basis):
    from rectangle_bounds import rectangular_support
    from spatial_query import intersect_bearings
    from knowledge_ledger import stamp
    if rays[0]['source']==rays[1]['source']:
        raise ValueError('two distinct views required for matching')
    result=intersect_bearings([r['originXYZ'] for r in rays],[r['centerDirectionXYZ'] for r in rays])
    check=rectangular_support(state,rays[0],rays[1],basis['mapTransformSha256'])
    result['rectangularSupport']=check
    result['receiverSeparationSeconds']=abs(stamp(rays[0]['camera']['observedAt'])-stamp(rays[1]['camera']['observedAt']))
    if check.get('status')=='separated-under-model':
        result.update(point=None,description='The recorded rectangles admit no common bearing under this calibrated model.')
    return result


def measure(state,receipts,method,basis,allowed,cfg):
    if method not in ('floor-contact','matched-centers','scan-surface','scan-landmarks','scan-observer'):
        raise ValueError('unknown catalog method')
    if len(receipts)!=(2 if method=='matched-centers' else 1) or any(r.get('answer',{}).get('type')!='box' for _,r in receipts):
        raise ValueError('catalog needs exact Box decisions')
    if not allowed:raise ValueError('no authorized catalog sources')
    q=str(Path(__file__).resolve().parents[1]/'question-loop-stage')
    if q not in sys.path:sys.path.append(q)
    from decision_views import selected_view
    from spatial_ray_search import decision_ray
    from scan_raycast import intersect_saved_ray
    from spatial_query import map_transform
    from localization_quality import prediction
    paths=[cfg.get('evidenceDb')]+[b.get('evidenceDb') for b in cfg.get('backends',{}).values()]
    tr,_,th=map_transform(state)
    if basis['mapTransformSha256']!=th:raise ValueError('geometry map frame mismatch')
    rays=[];quality=[]
    for eid,r in receipts:
        v=selected_view(r,None)
        if not v or v['source'] not in allowed:raise ValueError('unauthorized catalog source')
        ray=decision_ray(state,eid,v['source'],set(allowed),[p for p in paths if p])
        if ray['mapTransformSha256']!=th:raise ValueError('geometry map frame mismatch')
        rays.append(ray);quality.append(prediction(r))
    mesh=cfg.get('scanMesh')
    if method=='scan-surface':
        if not mesh:raise ValueError('catalog scan unavailable')
        result=intersect_saved_ray(state,mesh,rays[0],tr,th)
        from image_geometry import describe_pixels
        from landmark_projection import compare_landmarks,compact_comparison
        result['imageGeometry']=describe_pixels(state,result)
        result['historicalLandmarks']=compact_comparison(compare_landmarks(state,mesh,rays,allowed))
        reason=None if result.get('status')=='hit' else 'no-scan-intersection'
    else:
        result=dict(schema=1,operation='catalog_box',coordinateFrame='station-display',units=tr['units'],
                    mapTransformSha256=th,method=method,geometryOnly=True,objectIdentityVerified=False,
                    rays=rays,localizations=quality)
        if method=='matched-centers':
            estimate=_pair(state,rays,basis)
            reason=None if estimate.get('point') is not None else 'no-common-forward-point'
        else:
            from floor_contact import floor_contact,empirical_support
            if method=='floor-contact':
                estimate=floor_contact(state,rays[0],full_box=True,standing_on_floor=True,mesh=mesh)
            elif method=='scan-observer':
                from scan_observer import measured_observer
                estimate=measured_observer(state,rays[0],cfg,allowed)
            else:
                estimate=empirical_support(state,rays[0])
            reason=None if estimate.get('status')=='conditional' else estimate.get('reason','unavailable')
        result['estimate']=estimate
    if map_transform(state)[2]!=th:raise ValueError('geometry map frame mismatch')
    return result,reason


def geometry(result,ident):
    """Record a reversible hypothesis, never a newly verified landmark."""
    estimate=result['estimate'];method=result['method']
    views=[r['camera'] for r in result['rays']]
    g=dict(radius=None,views=views,catalogMethod=method,localizations=result['localizations'],
           sourceGeometryReceiptId=ident,objectDepthVerified=False)
    if method=='floor-contact':
        g.update(type='conditional-floor-contact',centerXYZ=estimate['centerXYZ'],
                 floorContactXYZ=estimate['contactXYZ'],topXYZ=estimate['topXYZ'],
                 footprint=estimate['footprint'],floorPlane=estimate['plane'],
                 conditionalBounds=estimate['uncertainty'],
                 uncertainty=estimate['assumption']+' A hidden base, cropped box or raised support can shift this estimate.')
    elif method=='scan-observer':
        g.update(type='conditional-scan-observer',centerXYZ=estimate['centerXYZ'],
                 observingCamera=estimate['selected'],indexSha256=estimate['indexSha256'],
                 conditionalBounds={'observerRange':estimate['selected']['fullRange'],
                                    'middleHalfOuter':estimate['selected']['middleHalfOuter'],
                                    'secondObserverRange':estimate.get('secondObserver',{}).get('range'),
                                    'floorComparison':estimate.get('floorComparison')},
                 uncertainty=estimate['assumption']+' The spread describes old feature ranges, not current depth precision.')
    elif method=='scan-landmarks':
        g.update(type='conditional-scan-landmarks',centerXYZ=estimate['centerXYZ'],
                 landmarks=estimate['landmarks'],conditionalBounds=estimate['uncertainty'],
                 uncertainty=estimate['assumption'])
    else:
        g.update(type='conditional-triangulated-point',centerXYZ=estimate['point'],
                 rayResiduals=estimate['rayResiduals'],rayAngleMinDegrees=estimate['rayAngleMinDegrees'],
                 receiverSeparationSeconds=estimate['receiverSeparationSeconds'],
                 rectangularSupport=estimate['rectangularSupport'],
                 uncertainty='Two recorded centers treated as the same stationary feature. Different visible faces and exposure times can shift this point.')
    g['geometryReceiptEvidence']={'id':ident,'result':result,'observedAt':max(v['observedAt'] for v in views)}
    return g
