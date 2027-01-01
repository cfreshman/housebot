"""Exact reprojection options for one original selection. No inference, pins or later images."""
from pathlib import Path
from contextlib import closing
import json


def _candidate(state,ray,cfg,basis,request_id,*,context=None,observer=None,allowed=()):
    import numpy as np
    from floor_contact import floor_contact,empirical_support
    from scan_raycast import intersect_saved_ray
    from spatial_query import map_transform
    args={'geometryId':request_id} if context else {'decisionEvidenceIds':[request_id]}
    tr,_,th=map_transform(state)
    if th!=ray['mapTransformSha256']:raise ValueError('map changed during catalog estimate')
    mesh=cfg.get('scanMesh')
    options=[];exclusions={}
    def record(method,center,why,uncertainty,**measures):
        if not np.isfinite(center).all():return
        options.append(dict(method=method,centerXYZ=center,basis=why,uncertainty=uncertainty,
                        arguments={**args,'catalog':{'method':method}},**measures))
    if context:
        import sensory_geometry
        def estimate(name):
            r,reason=sensory_geometry.measure(state,context,[],name,basis,list(context['item']['sources']),cfg)
            return r.get('estimate')or {'reason':reason}
        try:floor=estimate('floor-contact')
        except (KeyError,ValueError,TypeError,ArithmeticError,OSError):floor={}
        try:cloud=estimate('scan-landmarks')
        except (KeyError,ValueError,TypeError,ArithmeticError,OSError):cloud={}
    else:
        floor=floor_contact(state,ray,full_box=True,standing_on_floor=True,mesh=mesh)
        cloud=empirical_support(state,ray)
    if floor.get('status')=='conditional':
        record('floor-contact',floor['centerXYZ'],'Visible base on the measured floor, upright object',
               'Conditional on the whole base being visible and on the floor.',contactXYZ=floor['contactXYZ'],
               axisOverhangPx=floor['uncertainty'].get('axisOverhangParentPx'))
    else:exclusions['floor-contact']=floor.get('reason','unsupported projection')
    if cloud.get('status')=='conditional':
        record('scan-landmarks',cloud['centerXYZ'],'Median historical landmark range in the target region',
               'May include background or nearer foreground.',sampleCount=cloud['landmarks']['count'],
               rangeExtent=cloud['uncertainty'].get('fullRange'),
               landmarkSupport={key:cloud['uncertainty'][key] for key in
                 ('rangeOfCenter','middleHalfOuter','fullRange','largestGap') if cloud['uncertainty'].get(key)is not None})
    else:exclusions['scan-landmarks']=cloud.get('reason','no landmark support')
    if observer is not None:
        from scan_observer import measured_observer
        support=measured_observer(state,ray,cfg,allowed,context=context,floor=floor,index=observer)
        if support.get('status')=='conditional':
            near=support['selected']
            stats=dict(tracks=near['uniqueTracks'],range=near['range'],middleHalf=near['middleHalfOuter'],
                       viewAngleDegrees=near['viewingAngleDegrees'],scanEyeDistance=near['eyeDistance'])
            if 'secondObserver' in support:
                peer=support['secondObserver']
                stats['secondCamera']=dict(range=peer['range'],sharedTracks=peer.get('sharedWithFirst'),
                    additionalTracks=peer.get('additionalTracks'),sameMedianTrack=peer.get('sameRepresentativeTrack'))
            if 'separateTracks' in support:
                alt=support['separateTracks']
                stats['excludingFirstTracks']=dict(range=alt['range'],tracks=alt['uniqueTracks'])
            if 'floorComparison' in support:
                stats['baseHeightIfUpright']=support['floorComparison']['lowerEdgeHeight']
            record('scan-observer',support['centerXYZ'],'Nearest scan camera with recorded features in this region',
                   'May see background. Agreement on a shared point adds no new depth evidence. Track spread is not depth precision. A negative upright base height falls below the floor plane.',
                   **stats)
        else:exclusions['scan-observer']=support.get('reason','unavailable')
    if mesh:
        try:
            scan=intersect_saved_ray(state,mesh,ray,tr,th)
            if scan['status']=='hit':
                support=scan['scanSupport'];face=support['crossings'][0][2]
                why={'back':'The first face points away from the camera. A reverse surface can misplace the object.',
                     'unknown':'The first face has no reliable orientation.',
                     'front':'The first surface faces this camera. The object may be nearer or farther.'}[face]
                record('scan-surface',scan['point'],'First historical mesh crossing',why,
                        firstFace=face,groups=support['groupCount'])
            else:exclusions['scan-surface']='no historical mesh hit'
        except (ValueError,TypeError,OSError,ArithmeticError,KeyError):exclusions['scan-surface']='unavailable'
    if map_transform(state)[2]!=th:raise ValueError('map changed during catalog estimate')
    fields={'options':options,'mapTransformSha256':th,'units':tr['units']}
    if exclusions:fields['unavailable']=exclusions
    return fields


def candidates(state,result,allowed,cfg,*,masks=False):
    from spatial_ray_search import decision_ray,decision_record
    from spatial_query import map_transform
    state=Path(state)
    items=[]
    if masks:
        for item in result.get('observations',[]):
            if item.get('type')=='mask':items.append((item['slot'],item['geometryId'],item))
    elif result.get('persisted'):
        for q,a in result['answers'].items():
            if a.get('type')=='box':items.append((q,result['evidenceIds'][q],a))
    if not items:return {}
    from decision_views import selected_view
    import sensory_geometry
    tr,_,th=map_transform(state)
    basis=dict(units=tr['units'],mapTransformSha256=th,coordinateFrame='station-display')
    dbs=[cfg['evidenceDb']]
    import os
    observer=None
    # A worker started before the client upgrade can only accept its original method enum.
    supported=os.environ.get('HOUSEBOT_CATALOG_METHODS','').split(',')
    if cfg.get('scanMesh') and 'scan-observer' in supported:
        try:
            from scan_observer import observation_index
            observer=observation_index(state,cfg['scanMesh'])
        except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):
            pass  # Optional on scans without a verified reciprocal-track index.
    trials=[]
    for name,identity,value in items:
        choice=dict(options=[])
        try:
            context=None
            if masks:
                context=sensory_geometry.resolve_geometry(state,identity,set(allowed),dbs)
                ray=context['ray']
                choice.update(geometryId=identity,subject=value['label'],labelConfidence=value.get('confidence'))
            else:
                r=decision_record(identity,dbs)
                v=selected_view(r,None)
                if not v or v.get('source') not in allowed or v.get('annotated'):continue
                choice.update(questionId=name,subject=r['question']['subject'],decisionEvidenceId=identity,
                              modelPredictedIoU=value.get('confidence')if value.get('confidenceType')=='predicted_iou'else None)
                ray=decision_ray(state,identity,v['source'],allowed,dbs)
            choice.update(source=ray['source'],observedAt=ray['camera']['observedAt'])
            choice.update(_candidate(state,ray,cfg,basis,identity,context=context,observer=observer,allowed=allowed))
        except (OSError,KeyError,TypeError,ValueError,IndexError,AttributeError,ArithmeticError):
            choice.update(status='unresolved',reason='Exact optical projection unavailable. The image observation remains usable.')
        trials.append(choice)
    if not trials:return {}
    return {'catalog':dict(tool='pin_spatial_thing',candidates=trials,
           use='Choose a supported assumption and add a name or existing entityId to its arguments. Centers are alternative estimates. Different assumptions can disagree.',
           placementWritten=False)}
