"""Provider-neutral measured world-region current camera selection. Never sends images."""
import hashlib,math
from question_evidence import read_frame,canonical
from ask_decision_adapter import image_region
from world_region import project_world_region
from world_region_alignment import verify_static_alignment
def acquire_world_views(state,point,radius,allowed_sources,diagnostics=None):
    def mark(stage):
        if diagnostics is not None:diagnostics['stage']=stage
    if not isinstance(point,list) or len(point)!=3 or not all(type(v) in (int,float) and math.isfinite(v) for v in point) or type(radius) not in (int,float) or not math.isfinite(radius) or radius<=0:raise ValueError('world region')
    if not allowed_sources:raise ValueError('no authorized camera source')
    mark('project-world')
    plan=project_world_region(state,point,radius,require_center=True)
    excludes=[v for v in plan['excluded'] if v.get('source') in allowed_sources];frames=[]
    mark('read-world-frames')
    for cam in plan['cameras']:
        src=cam['source']
        if src not in allowed_sources:continue
        try:
            f,raw=read_frame(src,state)
            clock=f.get('clock',{})
            from enrolled_view import packet
            if cam.get('opticalKind')=='pinhole-radial-v1':
                if not packet(f) or not (f.get('lensContext')or{}).get('cameraGeometryValid'):
                    excludes.append({'source':src,'reason':'independently registered camera packet unavailable'});continue
            elif type(clock.get('sourcePts')) is not int or not clock.get('transportEpoch') or not clock.get('decoderEpoch') or not clock.get('sourceTimebaseDenominator') or not clock.get('sourceTimebaseNumerator'):
                excludes.append({'source':src,'reason':'exact source PTS unavailable'});continue
            frames.append((cam,f,raw))
        except Exception as e:excludes.append({'source':src,'reason':type(e).__name__})
    mark('verify-static-view')
    selected=[]
    for cam,f,raw in frames:
        try:
            alignment=verify_static_alignment(state,cam,f,raw,preserve_for_map=plan['mapTransformSha256'])
            if not alignment.get('verifiedSameView'):
                excludes.append({'source':cam['source'],'reason':alignment.get('reason'),'alignment':alignment});continue
            view,crop=image_region(f,raw,cam['region'])
            view['staticWorldProjection']={'point':point,'radius':radius,'units':plan['units'],'mapTransformSha256':plan['mapTransformSha256'],'geometryStatus':'last-known-calibration-optically-reverified' if not cam.get('eligibleForCurrentCrop') else 'current-authority-optically-reverified','registrationGeneration':alignment['registrationGeneration'],'registrationSha256':alignment['registrationSha256'],'lensEpoch':alignment['lensEpoch'],'visibility':'target center is in calibrated image; occlusion unknown','centerNormalized':cam.get('centerNormalized'),'centerInCalibratedImage':True,'alignment':alignment}
            if 'centerProjection' in cam:
                view['staticWorldProjection']['centerProjection']=cam['centerProjection']
            selected.append((view,crop))
        except Exception as e:excludes.append({'source':cam['source'],'reason':type(e).__name__})
    if not selected:raise RuntimeError('no exact current world-region view verified')
    return plan,selected,excludes
def world_receipt(plan,selected,excludes,point,radius):
    ident=hashlib.sha256(canonical([{'source':v['source'],'parentSha256':v.get('parentSha256'),'sha256':v['sha256'],'observedAt':v['observedAt'],'registrationSha256':v['staticWorldProjection']['registrationSha256']} for v in selected]).encode()).hexdigest()
    times=sorted(v['observedAt'] for v in selected)
    return {'source':'world-region','sources':[v['source'] for v in selected],'observedAt':times[-1],
      'observationInterval':{'firstReceiverObservedAt':times[0],'lastReceiverObservedAt':times[-1],'synchronization':'not established'},
      'sha256':ident,'frameVersion':'multi-view:'+ident,'mode':'current world-region crop estimates',
      'worldGeometryEligible':all(v.get('worldGeometryEligible') for v in selected),'staticCalibrationOpticallyReverified':True,
      'worldRegion':{'point':point,'radius':radius,'units':plan['units'],'coordinateFrame':plan['coordinateFrame'],'mapTransformSha256':plan['mapTransformSha256']},
      'views':selected,'excluded':excludes,'timeBasis':'Receiver arrivals and per-source clocks where recorded. Exposure synchronization is unknown.'}