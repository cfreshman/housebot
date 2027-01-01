"""Explicit one-shot shadow runner. Default is metadata/2D inventory only. No production writes.
For the actual private cohort, run on an admitted offline/local worker with verified model files.
"""
import argparse,hashlib,json,pathlib,sys,time,re

def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser();p.add_argument('--camera-lens-dir',required=True);group=p.add_mutually_exclusive_group(required=True);group.add_argument('--state');group.add_argument('--cohort');p.add_argument('--case-id');p.add_argument('--source',action='append');p.add_argument('--output',required=True);p.add_argument('--run-model',action='store_true');p.add_argument('--official-model-root');p.add_argument('--backbone-weights');p.add_argument('--joint-weights');p.add_argument('--device',default='cpu');a=p.parse_args()
    sys.path.insert(0,a.camera_lens_dir)
    import numpy as np
    from shadow_evidence_adapter import collect_once,archive_envelope
    from shadow_pose_pipeline import ShadowJointPose,choose_bundle,frame_receipt,observed_2d
    from joint_pose_geometry import room_frame
    if a.state:
        evidence,basis,room,notices=collect_once(a.state,a.source)
    else:
        root=pathlib.Path(a.cohort).resolve();doc=json.loads((root/'manifest.json').read_text());case=next(c for c in doc['cases']if c['caseId']==a.case_id);assert len(case['frameRefs'])<=5 and all(re.fullmatch(r'[A-Za-z0-9_-]+-[0-9a-f]{64}',k) for k in case['frameRefs'])
        evidence=[archive_envelope(doc['frames'][k],(root/'frames'/f'{k}.jpg').read_bytes())for k in case['frameRefs']]
        floor=doc['floor'];room=room_frame(floor['normal'],floor['offset'],doc['scale']);basis=np.asarray(next(iter(doc['frames'].values()))['historicalMeta']['historicalCalibration']['mapBasis']);notices=[]
    eligible=choose_bundle(evidence)
    # Inventory never imports or loads Torch. No 3D candidate fabrication on missing views.
    if not a.run_model:
        result={'kind':'shadow-inventory-only','sourceReceipts':[frame_receipt(e)for e in evidence],'observations2d':[{'source':e['source'],'poses':observed_2d(e)}for e in evidence],'eligibleSources':[e['source']for e in eligible],'notices':notices,'productionAccepted':False,'reason':'no model invocation requested','clock':'receiver arrival only; exposure uncertainty unknown'}
    elif len(eligible)<2:
        result=ShadowJointPose(lambda *args: (_ for _ in ()).throw(RuntimeError('unexpected model invocation'))).process(evidence,basis,room)
    else:
        if not all((a.official_model_root,a.backbone_weights,a.joint_weights)):raise ValueError('explicit official model source and exact weights required')
        # Weights are already user-owned on admitted worker; never download or allocate until actual two-view bundle exists.
        assert sha(a.backbone_weights)=='709b82590f66aa2f806c3db433e263e8122ff44b76e82f7604f82e49ed739a75';assert sha(a.joint_weights)=='13f342d9093b535337cafddbf82b2a7aa55332b53651582a4e5176c3551eaa46'
        import torch,cv2
        torch.set_num_threads(1);torch.set_num_interop_threads(1);cv2.setNumThreads(1)
        sys.path.insert(0,str(pathlib.Path(a.official_model_root)/'lib'))
        from core.config import config,update_config
        from models import resnet,faster_voxelpose
        from joint_pose_pipeline import FasterVoxelPoseBackend
        update_config(str(pathlib.Path(a.official_model_root)/'demo/config.yaml'));config.DEVICE=a.device;config.DATASET.ORI_IMAGE_SIZE=[960,512];config.DATASET.IMAGE_SIZE=[960,512]
        # Do not use Panoptic room bounds as Housebot defaults. Frame all known calibration origins only if actual scanned floor is supplied; archive runner uses actual floor polygon.
        if a.cohort:pts=room.points_to_mm(np.concatenate([np.asarray(x)for x in doc['floor']['outlines']]))
        else:
            station=json.loads((pathlib.Path(a.state)/'station-room.json').read_text());pts=room.points_to_mm(np.concatenate([np.asarray(x)for x in station['room']['floor']['outlines']]))
        lo=pts.min(0);hi=pts.max(0);config.CAPTURE_SPEC.SPACE_CENTER=[float((lo[0]+hi[0])*.5),float((lo[1]+hi[1])*.5),1000.]
        # Fixed pretrained model range (8m x8m), refuse rooms exceeding range rather than pretending complete coverage; future separate scan-derived chunking.
        if max(hi[:2]-lo[:2])>=7500:raise ValueError('room exceeds tested pretrained capture range')
        backbone=resnet.get(config).eval().to(a.device);model=faster_voxelpose.get(config).eval().to(a.device);backbone.load_state_dict(torch.load(a.backbone_weights,map_location=a.device,weights_only=True),strict=True);model.load_state_dict(torch.load(a.joint_weights,map_location=a.device,weights_only=True),strict=True)
        result=ShadowJointPose(FasterVoxelPoseBackend(torch,backbone,model,a.device)).process(evidence,basis,room)
    result['notices']=notices;result['shadowReceiptAtUnix']=time.time()
    out=pathlib.Path(a.output).resolve()
    if a.state and out.is_relative_to(pathlib.Path(a.state).resolve()):raise ValueError('shadow output cannot be written into live state')
    out.parent.mkdir(parents=True,exist_ok=True);tmp=out.with_suffix(out.suffix+'.tmp');tmp.write_text(json.dumps(result,separators=(',',':')));tmp.replace(out)
    print(json.dumps({'kind':result['kind'],'candidateCount':result.get('candidateCount',0),'productionAccepted':False,'inferenceSources':result.get('inferenceSources',[]),'holdoutSources':result.get('holdoutSources',[])}))
if __name__=='__main__':main()

