"""One shared learned 3D skeleton in a read-only SHADOW lane.
All world candidates stay provisional, with measured independent evidence per source.
No live baseline, map, service or model threshold is changed by this module.
"""
from collections import OrderedDict
import hashlib,math,time,json
import numpy as np,cv2
from camera_lens import camera_points_to_uv,pixel_to_tangent
from joint_pose_geometry import camera_configuration_key,project_result,rectify

PANOPTIC_TO_OBSERVED=((11,12),(0,),(23,24),(11,),(13,),(15,),(23,),(25,),(27,),(12,),(14,),(16,),(24,),(26,),(28,))
# Correct Panoptic right knee index13 => MediaPipe right knee26; right ankle14 =>28.
OFFICIAL_SCORE=.30

def exact_frame(e):
    return isinstance(e.get('frameBytes'),bytes) and hashlib.sha256(e['frameBytes']).hexdigest()==e.get('frameSha256') and bool(e.get('source')) and bool(e.get('observedAt'))
def observed_2d(e):
    p=e.get('observed2d') or {};return p.get('poses',[]) if p.get('frameSha256')==e.get('frameSha256') and p.get('observedAt')==e.get('observedAt') else []
def crop_boxes(e):
    p=e.get('observed2d') or {};return p.get('candidateBoxes',[]) if p.get('frameSha256')==e.get('frameSha256') and p.get('observedAt')==e.get('observedAt') else []
def geometry_ok(e):
    g=e.get('geometry') or {}
    return exact_frame(e) and g.get('verified') is True and g.get('frameSha256')==e.get('frameSha256') and g.get('observedAt')==e.get('observedAt') and bool(g.get('registrationGeneration')) and bool(g.get('registrationSha256')) and bool(g.get('mapTransformSha256')) and bool(g.get('lensEpoch')) and isinstance(g.get('camera'),dict)

def choose_bundle(evidence,max_arrival_skew=.150,max_views=4):
    # Shadow only: receiver arrival is NOT common exposure. Use one exact frame per source, same map.
    valid=[e for e in evidence if geometry_ok(e) and isinstance(e.get('arrivalUnix'),(int,float)) and math.isfinite(e['arrivalUnix']) and len(crop_boxes(e))==1 and len(observed_2d(e))==1]
    best=[];bestkey=None
    for anchor in valid:
        candidates=[e for e in valid if e['geometry']['mapTransformSha256']==anchor['geometry']['mapTransformSha256'] and abs(e['arrivalUnix']-anchor['arrivalUnix'])<=max_arrival_skew]
        selected=[];seen=set()
        for e in sorted(candidates,key=lambda e:(abs(e['arrivalUnix']-anchor['arrivalUnix']),e['source'])):
            if e['source'] in seen:continue
            if selected and max(abs(e['arrivalUnix']-x['arrivalUnix'])for x in selected)>max_arrival_skew:continue
            selected.append(e);seen.add(e['source'])
            if len(selected)>=max_views:break
        if not selected:continue
        skew=max(e['arrivalUnix'] for e in selected)-min(e['arrivalUnix']for e in selected);key=(len(selected),-skew,max(e['arrivalUnix']for e in selected))
        if bestkey is None or key>bestkey:best,bestkey=selected,key
    return sorted(best,key=lambda e:e['source'])

def roi_projection_map(cam,fc,ccx,ccy,width,height,base=None):
    # Compose the current virtual pinhole ROI with the same precomputed calibrated
    # optical remap. OpenCV interpolates coordinate fields, not an already-resampled
    # video image; the original frame is resampled exactly once. Outside known
    # map support, evaluate the original optical function directly, not extrapolate.
    X,Y=np.meshgrid(np.arange(width),np.arange(height))
    tx=(X-ccx)/fc;ty=(Y-ccy)/fc
    if base is None:
        uv,known=camera_points_to_uv(np.stack([tx,ty,np.ones_like(tx)],axis=-1).reshape(-1,3),cam)
        return uv.reshape(height,width,2),known.reshape(height,width)
    mc,base_uv,base_valid=base
    mx=(tx*mc['fx']+mc['cx']).astype(np.float32);my=(ty*mc['fy']+mc['cy']).astype(np.float32)
    uv=cv2.remap(base_uv.astype(np.float32,copy=False),mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
    # Boundary pixels use the exact optical function, including the map edge and
    # measured lens-support boundary; only the known interior is interpolated.
    interior=cv2.erode(base_valid.astype(np.uint8,copy=False),np.ones((3,3),np.uint8),borderType=cv2.BORDER_CONSTANT,borderValue=0).astype(np.float32)
    known=cv2.remap(interior,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)==1.
    unknown=~known
    if unknown.any():
        q=np.column_stack([tx[unknown],ty[unknown],np.ones(int(unknown.sum()))]);direct,valid=camera_points_to_uv(q,cam)
        uv[unknown]=direct;known[unknown]=valid
    return uv,known

def roi_rectified(e,basis,room,width=960,height=512,base=None):
    # Same proven optical model and virtual pinhole as shared rectifier, but compute only coarse tangent fit before direct ROI remap.
    cam=e['geometry']['camera'];p=observed_2d(e)[0];box=np.asarray(crop_boxes(e)[0],float)
    if box.shape!=(4,) or not np.isfinite(box).all() or not np.all(box[2:]>box[:2]):raise ValueError('invalid exact source person crop')
    if base is not None and base[1].shape[:2]==(height,width):
        f,cx,cy=base[0]['fx'],base[0]['cx'],base[0]['cy']
    else:
        base=None;xx,yy=np.meshgrid(np.linspace(0,1,65),np.linspace(0,1,37));tan,valid=pixel_to_tangent(np.column_stack([xx.ravel(),yy.ravel()]),cam)
        if valid.sum()<100:raise ValueError('insufficient optical model support')
        extent=np.maximum(np.quantile(np.abs(tan[valid]),.94,axis=0),.05);cx=(width-1)/2;cy=(height-1)/2;f=float(min(cx/extent[0],cy/extent[1]));
    xx,yy=np.meshgrid(np.linspace(box[0],box[2],7),np.linspace(box[1],box[3],7));detector=np.column_stack([xx.ravel(),yy.ravel()]);observed=np.array([[v['x'],v['y']]for v in p if (v.get('visibility')or 0)>.55 and 0<=v['x']<=1 and 0<=v['y']<=1]);
    if len(observed)<6:raise ValueError('insufficient exact observed body support')
    t,ok=pixel_to_tangent(np.vstack([detector,observed]),cam)
    if ok.sum()<15:raise ValueError('crop outside verified lens support')
    xy=t[ok]*f+[cx,cy];lo=xy.min(0);hi=xy.max(0);center=(lo+hi)/2;aspect=width/height;h=1.5*max(hi[1]-lo[1],(hi[0]-lo[0])/aspect)
    if not 10<h<2000:raise ValueError('unusable body crop scale')
    left,top=center-np.array([h*aspect,h])/2;scale=height/h;fc=f*scale;ccx=(cx-left)*scale;ccy=(cy-top)*scale
    R=np.asarray(cam['R_world_to_camera'])@np.asarray(basis)@room.display_to_model.T;T=room.points_to_mm(cam['position_display']);mc={'R':R.tolist(),'T':T.reshape(3,1).tolist(),'fx':fc,'fy':fc,'cx':ccx,'cy':ccy,'k':[[0.],[0.],[0.]],'p':[[0.],[0.]]}
    if not np.allclose(R@R.T,np.eye(3),atol=.01) or np.linalg.det(R)<.99:raise ValueError('bad rectified orientation')
    uv,known=roi_projection_map(cam,fc,ccx,ccy,width,height,base)
    attached=e.get('nativeFrame')
    if attached is not None:
        from native_roi_ring import sha
        nr=attached['receipt'];rgb=attached['rgb']
        if nr['parentIdentity'][:3]!=[e['source'],e['observedAt'],e['frameSha256']] or sha(rgb.tobytes())!=nr['sha256']:raise ValueError('native attachment provenance mismatch')
        native=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
    else:
        native=cv2.imdecode(np.frombuffer(e['frameBytes'],np.uint8),cv2.IMREAD_COLOR|cv2.IMREAD_IGNORE_ORIENTATION)
    if native is None:raise ValueError('exact frame decode failed')
    h0,w0=native.shape[:2];dims=np.array([w0,h0]);
    if [w0,h0]!=([attached['receipt']['width'],attached['receipt']['height']] if attached else [e['width'],e['height']]):raise ValueError('native dimension receipt mismatch')
    diag=float(np.linalg.norm((observed.max(0)-observed.min(0))*dims));img=rectify(cv2.cvtColor(native,cv2.COLOR_BGR2RGB),uv,known)
    return {'source':e['source'],'registrationGeneration':e['geometry']['registrationGeneration'],'modelCamera':mc,'rgb':img,'magnification':float(scale),'knownFraction':float(known.mean()),'bodyDiagonalPx':diag,'observed':p,'dimensions':dims.tolist()}

def source_comparator(candidate,e,body_diag=None):
    ref=observed_2d(e);p=candidate['nativeProjections'].get(e['source'])
    if len(ref)!=1 or not p:return {'status':'independent-2d-unavailable','comparableJoints':0}
    ref=ref[0];nr=(e.get('nativeFrame')or{}).get('receipt');dims=np.array([nr['width'],nr['height']]if nr else [e['width'],e['height']]);errors=[];visible=[]
    if body_diag is None:
        xy=np.array([[x['x'],x['y']]for x in ref if (x.get('visibility')or 0)>.55]);body_diag=float(np.linalg.norm((xy.max(0)-xy.min(0))*dims)) if len(xy)>1 else 0.
    for j,indices in enumerate(PANOPTIC_TO_OBSERVED):
        if j>=len(p['valid']) or not p['valid'][j] or any(k>=len(ref)or (ref[k].get('visibility')or 0)<=.6 for k in indices):continue
        actual=np.mean([[ref[k]['x'],ref[k]['y']]for k in indices],axis=0);delta=(np.asarray(p['normalizedUV'][j])-actual)*dims;errors.append(float(np.linalg.norm(delta)))
    return {'status':'independent-2d-comparator' if errors else 'no-comparable-visible-joints','comparableJoints':len(errors),'projectedVisibleJoints':sum(p['valid']),'medianNativePx':float(np.median(errors)) if errors else None,'p90NativePx':float(np.quantile(errors,.9)) if errors else None,'normalizedMedianBodyDiagonal':float(np.median(errors))/body_diag if errors and body_diag>5 else None,'observedBodyDiagonalPx':body_diag}

def frame_receipt(e):
    g=e.get('geometry')or {};return {'source':e['source'],'frameSha256':e.get('frameSha256'),'observedAt':e.get('observedAt'),'arrivalUnix':e.get('arrivalUnix'),'captureClock':e.get('captureClock'),'registrationGeneration':g.get('registrationGeneration'),'registrationSha256':g.get('registrationSha256'),'mapTransformSha256':g.get('mapTransformSha256'),'lensEpoch':g.get('lensEpoch'),'geometryVerified':geometry_ok(e),'nativeFrameReceipt':(e.get('nativeFrame')or{}).get('receipt'),'comparatorObservationId':(e.get('observed2d')or {}).get('observationId')}

class ShadowJointPose:
    def __init__(self,backend,cache_limit=8,max_views=4):
        self.backend=backend;self.cache=OrderedDict();self.cache_limit=cache_limit;self.max_views=max_views
    def process(self,evidence,basis,room):
        evidence=[e for e in evidence if exact_frame(e)];observations=[{'source':e['source'],'receipt':frame_receipt(e),'poses':observed_2d(e),'status':'observed-2d' if observed_2d(e) else 'no-exact-2d-observation'}for e in evidence]
        chosen=choose_bundle(evidence,max_views=self.max_views);base={'schema':1,'scope':'shadow-only; no map or live pose mutation','observations2d':observations,'productionAccepted':False,'clock':{'basis':'receiver arrival comparison only','physicalCaptureUncertaintySeconds':None,'verifiedSynchronized':False},'candidateGeometry':'provisional','candidates':[]}
        fallback=lambda reason:{**base,'kind':'observed-2d-only' if any(x['poses']for x in observations)else 'no-exact-2d-observation','reason':reason,'inferenceSources':[],'holdoutSources':[]}
        if len(chosen)<2:return fallback('fewer than two exact calibrated sampled views with current single-person crop; no 3D inference')
        # At least one independent held-out camera if three or more qualified; never use held-out to construct the learned pose.
        inputs=chosen[:-1] if len(chosen)>=3 else chosen;holdout=chosen[-1:]if len(chosen)>=3 else [];prepared=[];timing=[]
        try:
            for e in inputs:
                key=(e['source'],e['frameSha256'],e['geometry']['registrationSha256'],e['geometry']['lensEpoch'],e['geometry']['mapTransformSha256'],(e.get('nativeFrame')or{}).get('receipt',{}).get('sha256'))
                if key not in self.cache:
                    t=time.perf_counter();r=roi_rectified(e,basis,room);timing.append(time.perf_counter()-t);self.cache[key]=r
                    while len(self.cache)>self.cache_limit:self.cache.popitem(last=False)
                self.cache.move_to_end(key);prepared.append(self.cache[key])
        except (ValueError,KeyError,TypeError) as exc:return fallback('exact calibrated ROI unavailable: '+str(exc))
        key=camera_configuration_key(prepared,room);t0=time.perf_counter()
        predictions=self.backend([p['rgb'] for p in prepared],[p['modelCamera']for p in prepared],key);elapsed=time.perf_counter()-t0
        cameras={e['source']:e['geometry']['camera']for e in chosen};receipts=[frame_receipt(e)for e in inputs];candidates=[]
        for p in predictions:
            pts=np.asarray(p['jointsMm'],float);score=float(p['confidence'])
            if pts.shape!=(15,3) or not np.isfinite(pts).all() or not math.isfinite(score):continue
            out=project_result(pts,cameras,basis,room,receipts);metrics={e['source']:{**source_comparator(out,e),'role':'held-out-validation' if e in holdout else 'input-independent-validation'}for e in chosen}
            ing=[v['normalizedMedianBodyDiagonal']for s,v in metrics.items()if s in {e['source']for e in inputs} and v.get('comparableJoints',0)>=3 and v.get('normalizedMedianBodyDiagonal')is not None];worst=max(ing) if len(ing)==len(inputs)else None
            candidates.append({'sharedPose':out,'modelConfidence':score,'passesPublishedFinalThreshold':score>=OFFICIAL_SCORE,'sourceValidation':metrics,'worstInputNormalizedResidual':worst,'geometryStatus':'provisional; never authoritative in shadow'})
        # Ranking is transparent research evidence, not a threshold or automatic track acceptance.
        rankable=[(i,c)for i,c in enumerate(candidates)if c['worstInputNormalizedResidual']is not None];best=min(rankable,key=lambda q:(q[1]['worstInputNormalizedResidual'],-q[1]['modelConfidence']))[0] if rankable else None
        skew=max(e['arrivalUnix']for e in chosen)-min(e['arrivalUnix']for e in chosen)
        return {**base,'kind':'joint-3d-shadow-candidates' if candidates else 'observed-2d-only','reason':'provisional only; optical synchronization and grouped calibration gate not established' if candidates else 'joint model emitted no valid proposal','inferenceSources':[e['source']for e in inputs],'holdoutSources':[e['source']for e in holdout],'sourceReceipts':[frame_receipt(e)for e in chosen],'arrivalSkewSeconds':skew,'candidateCount':len(candidates),'candidates':candidates,'diagnosticBestCandidateIndex':best,'rectificationColdSeconds':sum(timing),'backendSeconds':elapsed,'configurationKey':key}


