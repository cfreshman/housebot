"""Joint model orchestration independent of frame capture, persistence and UI.
Inputs are already-authorized consented frames with exact native receipts and current optical calibration.
No model admission, production I/O, upload, or independent pose fusion here.
"""
import numpy as np
import cv2,hashlib
from collections import OrderedDict
from joint_pose_geometry import rectifier,rectify,select_bundle,camera_configuration_key,project_result

class JointPosePipeline:
    def __init__(self,backend, max_rectifiers=8, threshold=.30):
        self.backend=backend;self.rectifiers=OrderedDict();self.max_rectifiers=max_rectifiers;self.threshold=threshold
    def process(self, candidate_frames, target_utc, basis,room,current_camera_models, observed_2d):
        selected=select_bundle(candidate_frames,target_utc)
        # Only accept exact broker bytes; decode the same byte string whose hash is cited.
        selected=[c for c in selected if isinstance(c.get('frameBytes'),bytes) and hashlib.sha256(c['frameBytes']).hexdigest()==c['frameSha256']]
        fallback={'kind':'observed-2d-only','joints3d':[],'observed2d':observed_2d,'depthStatus':'unestablished','reason':'insufficient current calibrated/time-aligned views'}
        if len(selected)<2:return fallback
        items=[];images=[]
        for c in selected:
            # Key includes stable canonical calibration, geometry and world-frame identity; never frame timestamp.
            key=camera_configuration_key([{**c,'modelCamera':c['camera']}],room)
            if key not in self.rectifiers:
                self.rectifiers[key]=rectifier(c['camera'],basis,room)
                while len(self.rectifiers)>self.max_rectifiers:self.rectifiers.popitem(last=False)
            self.rectifiers.move_to_end(key);modelcam,uv,valid=self.rectifiers[key]
            decoded=cv2.imdecode(np.frombuffer(c['frameBytes'],np.uint8),cv2.IMREAD_COLOR|cv2.IMREAD_IGNORE_ORIENTATION)
            if decoded is None:return {**fallback,'reason':'exact broker frame could not decode'}
            images.append(rectify(cv2.cvtColor(decoded,cv2.COLOR_BGR2RGB),uv,valid));items.append({**c,'modelCamera':modelcam})
        key=camera_configuration_key(items,room)
        # Backend returns one joint neural world prediction; it does not produce independent final per-camera skeletons.
        predictions=self.backend(images,[c['modelCamera'] for c in items],key)
        receipts=[{k:c[k] for k in ('source','captureEpoch','frameSha256','registrationGeneration','exposureUtc','exposureUncertaintySeconds')} for c in items]
        poses=[]
        for p in predictions:
            x=np.asarray(p['jointsMm'],float);score=float(p['confidence'])
            if score<self.threshold or not np.isfinite(score) or x.shape!=(15,3) or not np.isfinite(x).all():continue
            pose=project_result(x,current_camera_models,basis,room,receipts);pose['confidence']=score;poses.append(pose)
        if not poses:return {**fallback,'reason':'joint model produced no accepted 3D prediction','sourceReceipts':receipts}
        return {'kind':'joint-multiview-3d','joints3d':poses,'observed2d':observed_2d,'depthStatus':'model-predicted','sourceReceipts':receipts,'configurationKey':key}

class FasterVoxelPoseBackend:
    """Lazy construction only after service owner admits GPU memory. Reviewed official modules must be imported by owner."""
    def __init__(self,torch,backbone,model,device):
        self.torch=torch;self.backbone=backbone;self.model=model;self.device=device;self.last_key=None;self.latest_quality=None
    def __call__(self,images,cameras,key):
        t=self.torch
        if self.last_key!=key:
            for module in self.model.modules():
                if hasattr(module,'sample_grid'):module.sample_grid.clear()
            self.last_key=key
        # Virtual rectifiers output exactly 960x512; configure model ORI_IMAGE_SIZE and IMAGE_SIZE both as [960,512].
        # Calibrations refer to those virtual pixels, so resize is identity.
        x=t.from_numpy(np.stack(images).transpose(0,3,1,2)).float().div_(255).to(self.device)
        mean=t.tensor([.485,.456,.406],device=self.device).view(1,3,1,1);std=t.tensor([.229,.224,.225],device=self.device).view(1,3,1,1)
        x=(x-mean)/std;affine=t.tensor([[1.,0.,0.],[0.,1.,0.]],device=self.device)
        # The official joint_net overwrites proposal_centers[...,4] in-place.
        # Capture only its original root validity/score (ten tiny numeric rows),
        # via a standard PyTorch hook before localization changes that tensor.
        # No second model call, output mutation or retention of joint coordinates.
        root_scores=[]
        def capture_root(_module,_inputs,outputs):
            root_scores.append(outputs[2][0,:,3:5].detach().clone())
        self.latest_quality=None
        handle=self.model.pose_net.register_forward_hook(capture_root)
        try:
            with t.inference_mode():
                fused,_,_,_,_=self.model(backbone=self.backbone,views=x.unsqueeze(0),meta={'seq':[key]},cameras={key:cameras},resize_transform=affine)
                out=fused[0].detach().cpu().numpy()
                original=root_scores[0].cpu().numpy() if len(root_scores)==1 else None
        finally:
            handle.remove()
        if original is not None:
            numeric=lambda v:float(v) if np.isfinite(v) else None
            self.latest_quality={'officialRootValidCount':int(np.count_nonzero(original[:,0]>=0)),
                'rootProposalScores':[numeric(r[1]) for r in original],
                'rootValidMask':[bool(r[0]>=0) for r in original],
                'localizedFinalScores':[numeric(a[0,4]) for a in out if a[0,3]>=0],
                'scoreBasis':'official FasterVoxelPose HDN pre-localization and JLN final confidence; distinct scores'}
        return [{'jointsMm':a[:,:3].tolist(),'confidence':float(a[0,4])} for a in out if a[0,3]>=0]

