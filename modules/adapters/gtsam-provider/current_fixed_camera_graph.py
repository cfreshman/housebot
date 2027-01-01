"""Native GTSAM iSAM2 on existing exact fixed-map camera registration factors."""
from pathlib import Path
import argparse,json,hashlib,time,resource
import numpy as np
import gtsam as G
from gtsam.symbol_shorthand import X,L
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def stats(pose,f,obs,threshold):
    cam=G.PinholeCameraCal3_S2(pose,G.Cal3_S2(f,f,0.,0.,0.));e=[]
    for r in obs:
        if not r['validLensRay']:e.append(float('inf'));continue
        p=np.asarray(r['xyz'])
        try:
            if pose.transformTo(p)[2]<=0:e.append(float('inf'));continue
            e.append(float(np.linalg.norm(cam.project(p)-np.asarray(r['tangentFocalPixels']))))
        except RuntimeError:e.append(float('inf'))
    e=np.asarray(e);ok=e<=threshold
    return {'total':len(e),'supportCount':int(ok.sum()),'medianSupportedPx':float(np.median(e[ok])) if ok.any() else None,'p90SupportedPx':float(np.quantile(e[ok],.9)) if ok.any() else None,'allClippedRmsPx':float(np.sqrt(np.mean(np.minimum(e,threshold*2)**2))),'nonfinite':int((~np.isfinite(e)).sum())}
def main(inp,out):
    evidence=json.loads(inp.read_text());assert evidence['kind']=='exact-existing-camera-registration-factor-evidence' and evidence['metric'] is False
    params=G.ISAM2Params();params.setFactorization('QR');isam=G.ISAM2(params);landmarks={};frames=[];batch_graph=G.NonlinearFactorGraph();batch_values=G.Values()
    start=time.perf_counter()
    for i,f in enumerate(evidence['frames'],1):
        assert f['sourceLandmarkIndexSha256']==evidence['landmarkIndexSha256'] and f['referenceDisplayTransformSha256']==evidence['referenceDisplayTransformSha256']
        old=G.Pose3(np.asarray(f['worldFromCamera']));K=G.Cal3_S2(f['focalPx'],f['focalPx'],0.,0.,0.)
        tr=[r for r in f['observations'] if r['usedInRefinement']];te=[r for r in f['observations'] if r['heldout']]
        assert len(tr)==f['trainingRows'] and len(te)==f['heldoutRows'] and not set(r['landmarkId'] for r in tr)&set(r['landmarkId'] for r in te)
        assert all(r['validLensRay'] and not r['heldout'] for r in tr)
        # Empirical covariance of training residual components only, not pose
        # ground truth. Standard Huber M-estimator on whitened residuals.
        cov=np.asarray(f['conditionalTrainingResidualCovariancePx2']);assert np.allclose(cov,np.cov(np.asarray([r['originalResidualFocalPx'] for r in tr]).T,ddof=1),rtol=1e-10,atol=1e-10)
        noise=G.noiseModel.Robust.Create(G.noiseModel.mEstimator.Huber.Create(1.345),G.noiseModel.Gaussian.Covariance(cov))
        g=G.NonlinearFactorGraph();v=G.Values();v.insert(X(i),old);batch_values.insert(X(i),old)
        for r in tr:
            pid=int(r['landmarkId']);p=np.asarray(r['xyz'])
            if pid not in landmarks:
                landmarks[pid]=p;v.insert(L(pid),p);batch_values.insert(L(pid),p);g.add(G.NonlinearEqualityPoint3(L(pid),p))
            else:assert np.array_equal(landmarks[pid],p)
            g.add(G.GenericProjectionFactorCal3_S2(np.asarray(r['tangentFocalPixels']),noise,X(i),L(pid),K))
        for j in range(g.size()):batch_graph.add(g.at(j))
        t=time.perf_counter();isam.update(g,v);isam.update();est=isam.calculateEstimate();duration=time.perf_counter()-t
        new=est.atPose3(X(i));th=f['heldoutSupportThresholdPx']
        frames.append({'source':f['source'],'sourceRegistrationSha256':f['registrationSha256'],'sourceRegistrationQualitySha256':f['registrationQualitySha256'],'sourceFrameSha256':f['frameSha256'],'sourceRegistrationGeneration':f['registrationGeneration'],'lensEpoch':f['lensEpoch'],'focalPx':f['focalPx'],'conditionalTrainingResidualCovariancePx2':cov.tolist(),'trainingFactors':len(tr),'heldoutFactorsExcluded':len(te),'before':{'train':stats(old,f['focalPx'],tr,th),'heldout':stats(old,f['focalPx'],te,th)},'afterInsert':{'train':stats(new,f['focalPx'],tr,th),'heldout':stats(new,f['focalPx'],te,th)},'nativeUpdateSeconds':duration})
    est=isam.calculateEstimate();batch=G.LevenbergMarquardtOptimizer(batch_graph,batch_values).optimize()
    for i,(f,r) in enumerate(zip(evidence['frames'],frames),1):
        old=G.Pose3(np.asarray(f['worldFromCamera']));new=est.atPose3(X(i));bp=batch.atPose3(X(i));tr=[row for row in f['observations'] if row['usedInRefinement']];te=[row for row in f['observations'] if row['heldout']];th=f['heldoutSupportThresholdPx']
        r['afterFinal']={'train':stats(new,f['focalPx'],tr,th),'heldout':stats(new,f['focalPx'],te,th)}
        r['batch']={'train':stats(bp,f['focalPx'],tr,th),'heldout':stats(bp,f['focalPx'],te,th)}
        delta=old.between(new);r['rotationChangeDegrees']=float(np.linalg.norm(G.Rot3.Logmap(delta.rotation()))*180/np.pi);r['translationChangeMapUnits']=float(np.linalg.norm(new.translation()-old.translation()));r['candidateWorldFromCamera']=new.matrix().tolist()
        try:
            pcov=isam.marginalCovariance(X(i));r['conditionalLinearizedPoseCovariance']=pcov.tolist() if np.isfinite(pcov).all() else None
        except RuntimeError:r['conditionalLinearizedPoseCovariance']=None
    intersection=set.intersection(*(set(r['landmarkId'] for r in f['observations'] if r['usedInRefinement']) for f in evidence['frames']))
    result={'schema':1,'kind':'native-fixed-reference-registration-candidate','sourceEvidenceSha256':sha(inp),'nativeSourceSha256':sha(Path(__file__)),'provider':'GTSAM native iSAM2 QR / Huber whitened measured training covariance / exact fixed point constraints','referenceFrame':evidence['referenceFrame'],'landmarkIndexSha256':evidence['landmarkIndexSha256'],'referenceDisplayTransformSha256':evidence['referenceDisplayTransformSha256'],'isAuthoritative':False,'mapModified':False,'metric':False,'units':evidence['units'],'captureTime':None,'nativeIncrementalFrames':len(frames),'fixedAnchors':len(landmarks),'sharedTrainingLandmarks':len(intersection),'betweenPoseFactors':0,'heldoutNeverUsed':True,'conditionalCovarianceNote':'Empirical training residual covariance, and optional linearized pose covariance conditional on fixed map points and associations. Not actual physical pose uncertainty.','frames':frames,'elapsedSeconds':time.perf_counter()-start,'maxRssMiB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/2**20}
    out.write_text(json.dumps(result,indent=2,allow_nan=False))
    print(json.dumps({k:result[k] for k in ('nativeIncrementalFrames','fixedAnchors','sharedTrainingLandmarks','elapsedSeconds','maxRssMiB')}))
    for r in frames:print(json.dumps({k:r[k] for k in ('source','before','afterFinal','batch','rotationChangeDegrees','translationChangeMapUnits','nativeUpdateSeconds')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();main(a.input,a.out)

