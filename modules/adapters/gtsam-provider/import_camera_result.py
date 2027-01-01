"""Store native fixed-reference pose result as immutable existing calibration evidence."""
from pathlib import Path
import argparse,hashlib,json,shutil
import numpy as np
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def ingest(state,evidence,receipt):
    state=Path(state).resolve();evidence=Path(evidence).resolve();receipt=Path(receipt).resolve()
    source=read(evidence);r=read(receipt);key=sha(evidence)
    assert r['kind']=='native-fixed-reference-registration-candidate' and r['sourceEvidenceSha256']==key and r['isAuthoritative'] is False and r['mapModified'] is False and r['metric'] is False and r['heldoutNeverUsed'] is True
    assert source['kind']=='exact-existing-camera-registration-factor-evidence' and source['referenceFrame']==r['referenceFrame'] and source['landmarkIndexSha256']==r['landmarkIndexSha256'] and source['referenceDisplayTransformSha256']==r['referenceDisplayTransformSha256']
    assert r['nativeIncrementalFrames']==len(r['frames'])==len(source['frames']) and r['betweenPoseFactors']==0
    for f,g in zip(source['frames'],r['frames']):
        assert f['source']==g['source'] and f['registrationSha256']==g['sourceRegistrationSha256'] and f['registrationQualitySha256']==g['sourceRegistrationQualitySha256'] and f['registrationGeneration']==g['sourceRegistrationGeneration'] and f['frameSha256']==g['sourceFrameSha256'] and f['lensEpoch']==g['lensEpoch'] and f['trainingRows']==g['trainingFactors'] and f['heldoutRows']==g['heldoutFactorsExcluded']
        assert np.array_equal(np.asarray(f['conditionalTrainingResidualCovariancePx2']),np.asarray(g['conditionalTrainingResidualCovariancePx2']))
        q=np.asarray(g['candidateWorldFromCamera']);assert q.shape==(4,4) and np.isfinite(q).all() and np.allclose(q[:3,:3]@q[:3,:3].T,np.eye(3),atol=1e-8) and np.linalg.det(q[:3,:3])>0 and np.allclose(q[3],[0,0,0,1],atol=1e-8)
    folder=state/'calibration/standard-pose-factors'/key;folder.mkdir(parents=True,exist_ok=True)
    for path,name in ((evidence,'source-factors.json'),(receipt,'receipt.json')):
        dest=folder/name
        if not dest.exists():shutil.copyfile(path,dest)
        assert sha(dest)==sha(path)
    return {'receiptSha256':sha(receipt),'sourceEvidenceSha256':key,'nativeIncrementalFrames':r['nativeIncrementalFrames'],'fixedAnchors':r['fixedAnchors'],'sharedTrainingLandmarks':r['sharedTrainingLandmarks']}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--state',required=True,type=Path);p.add_argument('--evidence',required=True,type=Path);p.add_argument('--receipt',required=True,type=Path);a=p.parse_args();print(json.dumps(ingest(a.state,a.evidence,a.receipt)))

