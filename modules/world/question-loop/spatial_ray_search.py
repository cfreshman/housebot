"""Deterministic active ray-depth proposals. No model calls, media output, or pin writes."""
import argparse,hashlib,json,math,time,re,sqlite3
from pathlib import Path
import numpy as np
from spatial_query import view,rays,vec,map_data,map_transform
from cone_bounds import conditional_range
from world_region import DIM,calibration_padding
from world_region import projection_snapshot,project_with_snapshot,sha,read,stamp

def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def make_ray(state,source,region):
    room,tr,B,th,reg,rec=view(state,source)
    return ray_from_calibration(source,region,B,th,reg,rec)

def ray_from_calibration(source,region,B,th,reg,rec):
    r=vec(region,4)
    if not (np.all(r>=0) and np.all(r<=1) and np.all(r[2:]>r[:2])):raise ValueError('ordered normalized region required')
    # Reference-raster search margin, independent of the transmitted image dimensions.
    pad=calibration_padding(rec.get('calibrationP90NativePx'),reg)
    lo=np.maximum(0,r[:2]-pad);hi=np.minimum(1,r[2:]+pad)
    grid=np.stack(np.meshgrid(np.linspace(lo[0],hi[0],33),np.linspace(lo[1],hi[1],33)),axis=-1).reshape(-1,2)
    d,ok=rays(grid,reg,B);center,cok=rays([(r[:2]+r[2:])/2],reg,B)
    if not cok[0] or not ok.any():raise ValueError('crop center outside verified calibrated support')
    D=center[0];alpha=float(np.max(np.arccos(np.clip(d[ok]@D,-1,1))))
    C=np.asarray(reg['position_display'],float)
    e={'schema':1,'source':source,'region':r.tolist(),'originXYZ':C.tolist(),'centerDirectionXYZ':D.tolist(),'halfAngleDegrees':math.degrees(alpha),'mapTransformSha256':th,'camera':rec,'validSamples':int(ok.sum()),'sampleCount':len(grid),'partialCalibration':not bool(ok.all()),'paddingNativePx':(pad*DIM).tolist(),'geometryOnly':True}
    return {**e,'rayEvidenceSha256':digest(e)}

def ray_alignment_status(lens,proof=None):
    """Explain recorded stages without inventing the reason for older missing evidence."""
    if lens.get('phase')!='settled':return {'status':'unavailable','reason':'lens is not settled'}
    if lens.get('cameraGeometryAuthority')!='independent-camera-registration':
        return {'status':'unavailable','reason':'independent registration unavailable'}
    if lens.get('cameraGeometryValid') is not True:
        return {'status':'unavailable','reason':'camera geometry unavailable for this frame'}
    if proof is None:return None
    comparison=(proof.get('sameViewEvidence') or {}).get('status')
    if proof.get('verifiedSameView') is True and comparison=='stable':
        return {'status':'verified','reason':'stable optical match to this exact frame'}
    reason=proof.get('reason') or 'exact optical alignment unavailable'
    if comparison and comparison!='stable':reason+=' ('+comparison+')'
    return {'status':'unavailable','reason':reason,'comparison':comparison}

def retain_exact_frame_witness(state,frame,raw):
    """Keep the image-space observation when a ray cannot be supported, and record why."""
    def unavailable(reason,**evidence):
        return {**frame,'rayAlignment':{'status':'unavailable','reason':reason,**evidence}}
    stage='lens-context'
    try:
        lens=frame.get('lensContext') or {}
        prior=ray_alignment_status(lens)
        if prior:return {**frame,'rayAlignment':prior}
        stage='map-transform'
        _,_,th=map_transform(state)
        from world_region_alignment import verify_static_alignment
        plan={'source':frame['source'],'registrationSha256':lens['registrationSha256'],'registrationGeneration':lens['cameraRegistrationGeneration'],'lensEpoch':lens['epoch']}
        stage='exact-frame-match'
        proof=verify_static_alignment(state,plan,frame,raw,preserve_for_map=th)
        outcome=ray_alignment_status(lens,proof)
        if not outcome or outcome['status']!='verified':
            return {**frame,'rayAlignment':outcome} if outcome else unavailable('optical check did not return a result')
        stage='map-recheck'
        if sha(Path(state)/'calibration/reference-display-transform.json')!=th:return unavailable('map changed during alignment')
        return {**frame,'rayAlignment':outcome,
                'decisionRayWitness':{'mapTransformSha256':th,'alignment':proof}}
    except Exception as exc:
        # Preserve a usable 2D answer. Exception messages can include private local paths.
        return unavailable('optical verification could not finish during '+stage,stage=stage,errorType=type(exc).__name__)


def decision_record(identity,decision_dbs):
    from contextlib import closing
    if not isinstance(identity,str) or re.fullmatch('[a-f0-9]{64}',identity) is None:raise ValueError('invalid decision receipt ID')
    rec=None
    for path in dict.fromkeys(decision_dbs):
        p=Path(path)
        if not p.is_file() or not p.stat().st_size:continue
        with closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            row=db.execute('SELECT receipt FROM decision_evidence WHERE id=?',(identity,)).fetchone()
        if row:
            rec=json.loads(row[0])
            if digest({k:v for k,v in rec.items() if k!='receivedAt'})!=identity or rec.get('kind')!='model_hypothesis':
                raise ValueError('decision receipt integrity mismatch')
            break
    if rec is None:raise ValueError('unknown decision receipt')
    return rec

def decision_ray(state,identity,source,allowed,decision_dbs,*,localization=None):
    """Resolve an immutable stored decision using exact matching retained optics."""
    rec=decision_record(identity,decision_dbs)
    from decision_views import selected_view,repeated_image,parent_region
    v=selected_view(rec,source)
    if source is None and v is not None:source=v['source']
    if source not in allowed:raise ValueError('select an authorized source from this decision')
    if v is None:raise ValueError('decision source unavailable or ambiguous')
    region=parent_region(rec,v)
    if region is None:raise ValueError('decision receipt does not contain an exact crop or box')
    # Archived exposure addresses can omit an earlier survey's exact
    # optical witness. The ordinary proof and retained calibration checks
    # below remain mandatory. A later or similar image cannot be used.
    from exact_scene_witness import bind
    bound=bind(state,v,allowed,rec['receivedAt'])
    B,th,reg,camera=retained_optics(state,source,bound)
    if bound.get('opticalReceipt'):camera['opticalReceipt']=bound['opticalReceipt']
    camera['decisionEvidenceId']=identity
    camera.update(repeated_image(rec,v))
    if localization is not None and rec['answer'].get('type')=='box':
        from localization_quality import prediction
        localization.update(prediction(rec) or {})
    return ray_from_calibration(source,region,B,th,reg,camera)

def retained_optics(state,source,v):
    """Identical optical witness chain for retained views. No new observation."""
    crop=v.get('region') or {}
    parent_size=crop.get('parentSize') or [v.get('width'),v.get('height')]
    if not isinstance(parent_size,list) or len(parent_size)!=2 or not all(type(n) is int and n>0 for n in parent_size):raise ValueError('decision image dimensions unavailable')
    _,B,th=map_transform(state)
    witness=v.get('decisionRayWitness') or v.get('staticWorldProjection') or {}
    a=witness.get('alignment') or {}; lens=v.get('lensContext') or {}
    parent=v.get('parentSha256') or (v.get('sha256') if not crop else None)
    if not (witness.get('mapTransformSha256')==th and a.get('verifiedSameView') is True
        and a.get('sameViewEvidence',{}).get('status')=='stable' and a.get('source')==source
        and a.get('frameSha256')==parent and isinstance(parent,str) and re.fullmatch('[a-f0-9]{64}',parent)
        and a.get('observedAt')==v.get('observedAt') and a.get('lensEpoch')==v.get('lensEpoch')):
        raise ValueError('exact decision frame optical witness unavailable')
    if lens and not (lens.get('cameraGeometryValid') is True and lens.get('cameraGeometryAuthority')=='independent-camera-registration'
        and lens.get('phase')=='settled' and lens.get('epoch')==a.get('lensEpoch')
        and lens.get('registrationSha256')==a.get('registrationSha256')
        and lens.get('cameraRegistrationGeneration')==a.get('registrationGeneration')):
        raise ValueError('decision lens authority conflicts')
    # Only exactly retained numeric calibration may interpret old pixels. Never use the
    # latest different registration or pretend that a historical exposure is current.
    from registration_history import registration_for_witness
    reg=registration_for_witness(state,source,witness,lens)
    rh=a['registrationSha256'];calibration=reg['lensCalibration']
    if sha(Path(state)/'calibration/reference-display-transform.json')!=th:raise ValueError('map changed')
    camera={'source':source,'observedAt':v['observedAt'],'frameSha256':parent,
      'width':parent_size[0],'height':parent_size[1],
      'registrationSha256':rh,'registrationGeneration':reg['registeredAt'],'lensEpoch':calibration['epoch'],
      'requestedMode':calibration.get('requestedMode'),'reportedMode':calibration.get('reportedMode'),
      'alignment':a['sameViewEvidence'],'calibrationP90NativePx':reg.get('p90_reprojection_px'),
      'captureStatus':'retained exact decision frame; not current visibility'}
    return B,th,reg,camera

def parse_ray(value,mapHash):
    if not isinstance(value,dict):raise ValueError('ray evidence required')
    e=dict(value);h=e.pop('rayEvidenceSha256',None)
    if h!=digest(e) or e.get('mapTransformSha256')!=mapHash or e.get('geometryOnly') is not True:raise ValueError('ray evidence altered or map changed')
    C=vec(e['originXYZ'],3);D=vec(e['centerDirectionXYZ'],3);a=math.radians(float(e['halfAngleDegrees']))
    if not math.isclose(float(np.linalg.norm(D)),1,abs_tol=1e-6) or not 0<=a<math.pi/2:raise ValueError('invalid ray direction/cone')
    return C,D,a

def bound_sphere(C,D,a,lo,hi):
    # Range measured along unit ray; every angular point of sampled cone frustum fits
    # enclosing sphere centered halfway along ray. Use exact endpoint/corner distances.
    mid=(lo+hi)*.5;radius=max(math.sqrt(max(0,t*t+mid*mid-2*t*mid*math.cos(a))) for t in (lo,hi))
    return C+D*mid,max(radius,.001)

def search(state,args):
    state=Path(state);room,tr,B,th=map_data(state);points=np.asarray(room['room']['points'],float)
    source_mode='current-exact-frame'
    e=args.get('rayEvidence')
    if e is None:e=make_ray(state,args['source'],args['region'])
    else:
        # Prior numeric ray remains in same map frame across lens changes. SHA verifies
        # serialization integrity only, not cryptographic authorship or current visibility.
        source_mode='caller-supplied historical ray evidence; current source view not reasserted'
    C,D,alpha=parse_ray(e,th);delta=points-C;depth=delta@D
    dn=np.linalg.norm(delta,axis=1);angles=np.arccos(np.clip(np.divide(depth,dn,out=np.zeros_like(depth),where=dn>1e-10),-1,1))
    mapDepth=dn[(depth>0)&(angles<=alpha)]
    # Measured map extent motivates initial exploration range, but is not a hard physical
    # room boundary or proof of absence beyond it.
    sceneExtent=float(np.max(dn));initial=[.02,max(.04,sceneExtent)]
    chosen=vec(args.get('depthInterval',initial),2)
    if not 0<chosen[0]<chosen[1]:raise ValueError('positive increasing depth interval required')
    intervals=[chosen.tolist()]
    corroboration=args.get('corroboratingRayEvidence')
    cross=None
    if corroboration is not None:
        if corroboration.get('source')==e.get('source'):raise ValueError('corroboration must be another camera')
        E,F,beta=parse_ray(corroboration,th)
        # For each sampled depth, use enclosing sphere of the input cone's angular section;
        # check whether its possible angular footprint intersects the corroborating cone.
        # This yields a sampled possible depth range, never proof of semantic matching.
        t=np.linspace(chosen[0],chosen[1],513);centers=C+t[:,None]*D
        rr=2*t*math.sin(alpha/2);v=centers-E;distance=np.linalg.norm(v,axis=1)
        theta=np.arccos(np.clip(np.divide(v@F,distance,out=np.zeros_like(distance),where=distance>1e-10),-1,1))
        extra=np.arcsin(np.clip(np.divide(rr,distance,out=np.ones_like(distance),where=distance>1e-10),0,1))
        hits=(distance<=rr)|(theta<=beta+extra)
        step=float(t[1]-t[0]);idx=np.flatnonzero(hits);runs=np.split(idx,np.flatnonzero(np.diff(idx)>1)+1) if len(idx) else []
        ranges=[[max(float(chosen[0]),float(t[k[0]]-step)),min(float(chosen[1]),float(t[k[-1]]+step))] for k in runs if len(k)]
        cross={'evidence':corroboration,'possibleOverlappingDepthIntervals':ranges,'samples':len(t),'sampleStep':step,'matchingStatus':'caller-proposed positive correspondence; independently verify exact Jev evidence and identity before pinning','note':'Sampled conservative angular overlap; does not establish simultaneity, visibility, semantic identity, or calibrated statistical uncertainty. No hit is unresolved, not negative object evidence.'}
        # Additional necessary constraint, never a forced match or pin.
        cross['commonPointBounds']=conditional_range(e,corroboration,chosen)
        from rectangle_bounds import rectangular_support
        cross['rectangularSupport']=rectangular_support(state,e,corroboration,th)
        if ranges:intervals=ranges
    count=args.get('count',4)
    if type(count)!=int or not 2<=count<=6:raise ValueError('count must be 2–6')
    # One numeric observation per peer for the entire search. Do not look up a
    # later frame for another depth bin or imply a future crop is the same image.
    snapshot=projection_snapshot(state,room=room)
    if snapshot['mapTransformSha256']!=th:raise ValueError('map changed during candidate projection')
    source_time=stamp((e.get('camera') or {}).get('observedAt'))
    for info,_ in snapshot['profiles']:
        frame=info['frameReceiptAtPlanning']
        peer_time=stamp(frame.get('observedAt'))
        frame['projectionAt']=snapshot['at']
        frame['receiverOffsetFromOriginMs']=round((peer_time-source_time)*1000,3) if source_time is not None and peer_time is not None else None
        frame['timeBasis']='receiver observations only; exposure alignment unknown'
        frame['imageReserved']=False
    # Split each disconnected range proportionally by length, at least one per range.
    total=sum(b-a for a,b in intervals);candidates=[]
    for lo,hi in intervals:
        n=max(1,min(count,round(count*(hi-lo)/total)))
        cuts=np.linspace(lo,hi,n+1)
        for a,b in zip(cuts[:-1],cuts[1:]):
            P,R=bound_sphere(C,D,alpha,float(a),float(b));plan=project_with_snapshot(snapshot,P,R)
            eligible=[{'source':v['source'],'region':v['region'],'registrationGeneration':v['registrationGeneration'],'registrationSha256':v['registrationSha256'],'lensEpoch':v['lensEpoch'],'frameReceiptAtPlanning':v['frameReceiptAtPlanning'],'visibility':v['visibility'],'geometryStatus':v['geometryStatus'],'partialCalibration':v.get('partialCalibration')} for v in plan['cameras'] if v.get('source')!=e['source'] and v.get('eligibleForCurrentCrop') is True]
            unavailable=[{'source':v['source'],'intersection':v.get('intersection'),'geometryStatus':v.get('geometryStatus'),'reason':v.get('reason')} for v in plan['excluded']+plan['cameras'] if v.get('source')!=e['source'] and not (v.get('eligibleForCurrentCrop') is True and v.get('region') is not None)]
            candidates.append({'id':digest([e['rayEvidenceSha256'],float(a),float(b)])[:20],'depthInterval':[float(a),float(b)],'point':P.tolist(),'radius':R,'mapLandmarksInConeInterval':int(((mapDepth>=a)&(mapDepth<=b)).sum()),'otherViewCrops':eligible,'otherViewUnavailableOrOutside':unavailable,'visibility':'unknown; possible geometric line of sight only'})
    if sha(state/'calibration/reference-display-transform.json')!=th:raise ValueError('map changed during candidate projection')
    return {'schema':1,'operation':'ray_search','coordinateFrame':'station-display','units':tr['units'],'mapTransformSha256':th,'rayEvidence':e,'rayEvidenceMode':source_mode,'depthInterval':chosen.tolist(),'historicalMapDepthRange':[float(mapDepth.min()),float(mapDepth.max())] if len(mapDepth) else None,'historicalMapLandmarkCountInCone':len(mapDepth),'initialExplorationDepthInterval':initial,'corroboration':cross,'candidates':candidates,'description':'Ask a typed, visibility-aware Jev question about the same object in the projected peer crop(s). Refine a genuinely corroborated candidate interval; no response or negative in one obstructed/unsupported view does not prove absence. Pinning requires independent exact matched point or evidence-bounded overlap, not a guessed depth. No metric calibration.'}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--args',required=True);a=p.parse_args();print(json.dumps(search(a.state,json.loads(a.args)),separators=(',',':'),allow_nan=False))
