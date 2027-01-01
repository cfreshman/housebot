"""Export exact existing fixed-camera registration factors, no images/descriptors."""
from pathlib import Path
import argparse,hashlib,json,sys
import numpy as np

def sha(b):return hashlib.sha256(b).hexdigest()
def run(state,lens_dir,sources):
    sys.path.insert(0,str(Path(lens_dir).resolve()))
    from camera_lens import pixel_to_tangent
    from registration_quality import encode
    base=Path(state)/'calibration';ref=(base/'reference-display-transform.json').read_bytes();refsha=sha(ref)
    with np.load(base/'map-descriptors-normal-light-v1.npz') as q:ids=q['ids'];xyz=q['xyz']
    digest=hashlib.sha256()
    for a in (ids,xyz):digest.update(encode([str(a.dtype),a.shape]));digest.update(memoryview(np.ascontiguousarray(a)).cast('B'))
    index_hash=digest.hexdigest();lut={}
    for i,p in zip(ids,xyz):
        i=int(i)
        if i in lut:assert np.array_equal(lut[i],p)
        else:lut[i]=p
    frames=[]
    for source in sources:
        b=(base/f'{source}-registration.json').read_bytes();r=json.loads(b);rh=sha(b)
        paths=[]
        for p in (base/'correspondence-quality'/f'source-{source}').glob('promoted-*.json'):
            receipt_data=p.read_bytes();receipt=json.loads(receipt_data)
            if receipt.get('source')==source and receipt['publishedRegistration']['sha256']==rh and receipt['publishedRegistration']['generation']==r['registeredAt']:paths.append((receipt_data,receipt))
        assert len(paths)==1
        raw,receipt=paths[0];q=receipt['quality'];assert q['mapTransformSha256']==refsha and q['landmarkIndexSha256']==index_hash
        assert q['columns']==['landmarkId','u','v','heldOutByRule','usedInRefinement','outcome','dxFocalPx','dyFocalPx','bearingErrorDegrees']
        rows=q['points'];X=np.asarray([lut[z[0]] for z in rows]);uv=np.asarray([z[1:3] for z in rows]);train=np.asarray([z[4] for z in rows],bool);held=np.asarray([z[3] for z in rows],bool)
        assert not (train&held).any() and all(bool(z[0]%5==0)==z[3] for z in rows)
        # Existing verified camera lens inverse; compare every scored residual to
        # its original persisted solver receipt before using the factors.
        tangent,valid=pixel_to_tangent(uv,r);R=np.asarray(r['R_world_to_camera']);t=np.asarray(r['t_world_to_camera']);cam=X@R.T+t
        residual=(cam[:,:2]/np.maximum(cam[:,2,None],1e-8)-tangent)*r['f']
        scored=np.asarray([z[6] is not None and z[7] is not None for z in rows]);observed=np.asarray([[z[6],z[7]] for z in rows],float)
        comparable=valid&scored;delta=np.linalg.norm(residual[comparable]-observed[comparable],axis=1);assert np.max(delta)<1e-8
        assert (valid[train]).all() and (cam[train,2]>0).all()
        cov=np.cov(residual[train].T,ddof=1);assert np.isfinite(cov).all() and min(np.linalg.eigvalsh(cov))>0
        world_from_camera=np.eye(4);world_from_camera[:3,:3]=R.T;world_from_camera[:3,3]=-R.T@t
        payload=[]
        for i,z in enumerate(rows):
            if not (train[i] or held[i]):continue
            payload.append({'landmarkId':z[0],'xyz':X[i].tolist(),'originalUv':uv[i].tolist(),'tangentFocalPixels':(tangent[i]*r['f']).tolist(),'validLensRay':bool(valid[i]),'heldout':bool(held[i]),'usedInRefinement':bool(train[i]),'originalResidualFocalPx':z[6:8],'originalOutcome':z[5]})
        frames.append({'source':source,'registrationSha256':rh,'registrationQualitySha256':sha(raw),'registrationGeneration':r['registeredAt'],'frameSha256':receipt['frameSha256'],'frameObservedAt':receipt['frameObservedAt'],'lensEpoch':receipt['lensEpoch'],'focalPx':r['f'],'worldFromCamera':world_from_camera.tolist(),'sourceLandmarkIndexSha256':index_hash,'referenceDisplayTransformSha256':refsha,'conditionalTrainingResidualCovariancePx2':cov.tolist(),'residualReproductionMaxPx':float(delta.max()),'trainingRows':int(train.sum()),'heldoutRows':int(held.sum()),'heldoutSupportThresholdPx':r['heldoutSupportThresholdPx'],'observations':payload})
    return {'schema':1,'kind':'exact-existing-camera-registration-factor-evidence','referenceFrame':'colmap-landmark-index:'+index_hash,'landmarkIndexSha256':index_hash,'referenceDisplayTransformSha256':refsha,'metric':False,'units':'unscaled map units','captureTime':None,'frames':frames}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',type=Path,required=True);p.add_argument('--lens-dir',type=Path,required=True);p.add_argument('--source',action='append',required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();r=run(a.state,a.lens_dir,a.source);a.out.write_text(json.dumps(r,separators=(',',':'),allow_nan=False));print(json.dumps({'sha256':sha(a.out.read_bytes()),'bytes':a.out.stat().st_size,'sources':[{'source':f['source'],'trainingRows':f['trainingRows'],'heldoutRows':f['heldoutRows'],'residualReproductionMaxPx':f['residualReproductionMaxPx']} for f in r['frames']]}))

