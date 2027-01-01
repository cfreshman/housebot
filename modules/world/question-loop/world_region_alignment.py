"""Validate last-known optics against an exact frame. Optionally retain numeric calibration.
Uses the existing CameraMotion ORB/Hamming/RANSAC alignment algorithm, never observe/publish.
An independent same-view match is not a new world registration or proof of object visibility.
"""
import hashlib,json,time,sys,datetime as dt
from pathlib import Path
import numpy as np
from world_region import read,optional,sha,stamp,project_world_region
PERCEPTION=Path(__file__).resolve().parent.parent.parent/'src/housebot/perception'
sys.path.insert(0,str(PERCEPTION))
def verify_static_alignment(state,plan,frame,raw,*,preserve_for_map=None):
    import cv2
    from camera_motion import CameraMotion,lens_motion_gate
    cv2.setNumThreads(1)
    state=Path(state);source=plan['source'];regPath=state/'calibration'/f'{source}-registration.json'
    reg_bytes=regPath.read_bytes()
    reg=json.loads(reg_bytes.decode('utf-8-sig'))
    from enrolled_view import fixed,current_binding
    external=fixed(state,source,reg)
    epoch={'epoch':reg['lensCalibration']['epoch']} if external else read(state/f'camera-lens-epoch-{source}.json')
    poseGuard=optional(state/'camera-registration-validity.json').get('sources',{}).get(source,{})
    d=hashlib.sha256(raw).hexdigest()
    base={'source':source,'frameSha256':d,'observedAt':frame.get('observedAt'),'registrationGeneration':reg.get('registeredAt'),
          'registrationSha256':hashlib.sha256(reg_bytes).hexdigest(),'lensEpoch':epoch.get('epoch'),'method':'existing background CameraMotion ORB/Hamming/RANSAC; exact captured frame against active registration keyframe, no producer state mutation','verifiedSameView':False}
    if frame.get('source')!=source or frame.get('sha256')!=d or base['registrationSha256']!=plan['registrationSha256'] or base['registrationGeneration']!=plan['registrationGeneration'] or base['lensEpoch']!=plan['lensEpoch']:return {**base,'reason':'frame or calibration receipt changed'}
    now=time.time();at=stamp(frame.get('observedAt'));first=stamp(epoch.get('firstFreshFrameAt'))
    if external:
        if at is None or not -.25<=now-at<=2 or not current_binding(state,source,reg_bytes,frame,preserve_for_map):
            return {**base,'reason':'fresh verified source packet unavailable'}
    elif at is None or first is None or not -.5<=now-at<=2 or at<first or lens_motion_gate(epoch,reg,frame.get('observedAt')) is not None:return {**base,'reason':'frame not fresh or current optics not acknowledged'}
    if poseGuard.get('registrationGeneration')==reg.get('registeredAt') and (poseGuard.get('relocalizeRequested') is True or poseGuard.get('motionStatus')=='moved'):return {**base,'reason':'known mount movement not re-registered'}
    keyframe=reg.get('keyframe');root=(state/'calibration').resolve()
    if not isinstance(keyframe,str):return {**base,'reason':'registration reference unavailable'}
    ref=(root/keyframe).resolve()
    if ref.parent!=root or not ref.is_file():return {**base,'reason':'registration reference not authorized'}
    reference_bytes=ref.read_bytes()
    current=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
    old=cv2.imdecode(np.frombuffer(reference_bytes,np.uint8),cv2.IMREAD_COLOR)
    if current is None or old is None:return {**base,'reason':'reference/frame unreadable'}
    if (current.shape[1],current.shape[0])!=(frame.get('width'),frame.get('height')):return {**base,'reason':'frame dimensions mismatch'}
    # Exact current accepted registration keyframe, same mode. No CameraMotion.observe call.
    m=CameraMotion.__new__(CameraMotion);m.orb=cv2.ORB_create(nfeatures=900,fastThreshold=15);m.matcher=cv2.BFMatcher(cv2.NORM_HAMMING)
    a=m.features(cv2.cvtColor(old,cv2.COLOR_BGR2RGB));b=m.features(cv2.cvtColor(current,cv2.COLOR_BGR2RGB));result=m.compare(a,b)
    # Recheck calibration and lens state after comparison before returning numeric witness.
    unchanged=sha(regPath)==base['registrationSha256'] and (current_binding(state,source,reg_bytes,frame,preserve_for_map)
               if external else read(state/f'camera-lens-epoch-{source}.json')==epoch)
    stable=bool(result.get('status')=='stable' and unchanged)
    proof={**base,'referenceSha256':hashlib.sha256(reference_bytes).hexdigest(),'sameViewEvidence':result,'verifiedSameView':stable,'reason':'same-view feature alignment verified; uses last-known static world registration, not a new current authority' if stable else 'static calibration not independently confirmed on this frame'}
    if stable and preserve_for_map is not None:
        from registration_history import preserve_registration
        try:
            preserve_registration(state,source,preserve_for_map,proof,reg_bytes)
        except (OSError, ValueError) as exc:
            # Keep the existing optical result usable if the archive is unavailable.
            proof['registrationHistory']={'status':'unavailable','errorType':type(exc).__name__}
    return proof

