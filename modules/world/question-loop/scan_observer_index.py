"""Offline numeric COLMAP observation index. No image or descriptor bytes needed."""
import hashlib,json,os,time
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from spatial_query import map_transform
from scan_raycast import scan_frame
from landmark_projection import _verified_landmarks,_reference_cameras


def checksum(path):
    with open(path,'rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def build_index(state,mesh,model_dir,destination,*,feature_bank=None):
    """Output has no labels, object IDs, pixel arrays, keypoints or feature descriptors."""
    start=time.perf_counter()
    state=Path(state);model_dir=Path(model_dir);path=Path(destination)
    tr,B,th=map_transform(state)
    M,frame_hash=scan_frame(state,mesh,th)
    _,structure_hash=_verified_landmarks(state,mesh,th)
    poses,pose_hash=_reference_cameras(state,mesh,th,structure_hash)
    if not poses:raise ValueError('no verified reference camera binding')
    paths=[model_dir/f for f in ('points3D.txt','images.txt','cameras.txt')]
    source={p.name:checksum(p) for p in paths}
    with paths[2].open() as f:
        camera_ids={int(line.split()[0]) for line in f if line.strip() and not line.startswith('#')}
    views={};names=[];centers=[];peak=0.
    with paths[1].open() as f:
        for line in f:
            if not line.strip() or line.startswith('#'):continue
            data=line.split();iid=int(data[0]);name=data[-1]
            if iid in views or int(data[8]) not in camera_ids:raise ValueError('invalid camera')
            rot=Rotation.from_quat([float(data[i])for i in (2,3,4,1)]).as_matrix()
            t=np.array(data[5:8],float)
            pos=M[:3,:3]@(-rot.T@t)+M[:3,3]
            peak=max(peak,float(np.linalg.norm(pos-poses[name])))
            entries=np.fromstring(next(f),dtype=float,sep=' ').reshape(-1,3)
            views[iid]=(len(names),entries[:,2].astype(np.int64),rot[2],t[2])
            names.append(name);centers.append(pos)
    if len(names)!=len(poses) or set(names)!=set(poses) or peak>1e-9:
        raise ValueError('pose index and scan differ')
    ids=[];xyz=[];links=[];counts=[];seen=set();duplicates=0;affected=0
    with paths[0].open() as f:
        for line in f:
            if not line.strip() or line.startswith('#'):continue
            data=line.split();pid=int(data[0]);pt=np.array(data[1:4],float)
            if pid in seen or not np.isfinite(pt).all():raise ValueError('invalid sparse point')
            seen.add(pid)
            if len(data[8:])%2:raise ValueError('incomplete track')
            observers=set()
            for eye,j in zip(data[8::2],data[9::2]):
                cam,backref,d,z=views[int(eye)];idx=int(j)
                if idx<0 or idx>=len(backref) or backref[idx]!=pid or d@pt+z<=0:
                    raise ValueError('nonreciprocal or nonforward map observation')
                observers.add(cam)
            repeat=len(data[8::2])-len(observers)
            duplicates+=repeat;affected+=int(repeat>0)
            ids.append(pid);xyz.append(pt);counts.append(len(observers));links.extend(sorted(observers))
    if len(links)+duplicates!=sum(int(np.count_nonzero(ref>=0)) for _,ref,_,_ in views.values()):
        raise ValueError('incomplete reciprocal coverage')
    ids=np.asarray(ids,np.int64)
    xyz=np.asarray(xyz)@M[:3,:3].T+M[:3,3]
    selected=np.ones(len(ids),bool)
    if feature_bank is not None:
        with np.load(feature_bank,allow_pickle=False) as bank:
            # Only numerical point IDs and XYZ. No descriptor access.
            keys,first=np.unique(bank['ids'],return_index=True)
            coords=(bank['xyz'][first]-tr['center'])@B
        order=np.argsort(ids);locations=order[np.searchsorted(ids[order],keys)]
        if not np.array_equal(keys,ids[locations]) or not np.allclose(coords,xyz[locations],atol=1e-9,rtol=0):
            raise ValueError('registration landmarks not in current scan')
        selected=np.isin(ids,keys)
    if source!={p.name:checksum(p) for p in paths} or th!=map_transform(state)[2]:
        raise ValueError('source changed during indexing')
    info=dict(schema=1,mesh=mesh['sha256'],map=th,meshToStation=frame_hash,
              verifiedPoses=pose_hash,structure=structure_hash,source=source,pointCount=len(ids),
              observedLinks=len(links),repeatedLinks=duplicates,pointsWithRepeats=affected,
              cameraCount=len(centers),maxPoseDelta=peak,
              registrationSubset=int(selected.sum()),hasRegistrationSubset=feature_bank is not None)
    payload=dict(xyz=xyz,ids=ids,registered=selected,centers=np.asarray(centers),
                 cameras=np.asarray(list(views),np.int64),observer=np.asarray(links,np.int32),
                 row=np.repeat(np.arange(len(ids),dtype=np.int32),counts),meta=np.asarray(json.dumps(info)))
    with path.open('wb') as f:np.savez(f,**payload)
    return dict(**info,sha256=checksum(path),bytes=path.stat().st_size,elapsedSeconds=time.perf_counter()-start)

