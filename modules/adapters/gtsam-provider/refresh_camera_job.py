"""Generation-based native registration diagnostic refresh contract.

No listener, scheduler, transport, graph store, or calibration mutation. Called
from the existing admitted compute job lifecycle after an accepted frame changes.
"""
from pathlib import Path
import argparse,hashlib,json,os,tempfile
from prepare_camera_evidence import run as prepare_factors
from import_camera_result import ingest

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_bytes())
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def key(value):return hashlib.sha256(canonical(value)).hexdigest()
def put(p,value):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);fd,name=tempfile.mkstemp(prefix='.registration-factors-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(canonical(value));f.flush();os.fsync(f.fileno())
        os.replace(name,p)
    finally:Path(name).unlink(missing_ok=True)
def source_identity(f):
    return {'source':f['source'],'registrationSha256':f['registrationSha256'],'registrationQualitySha256':f['registrationQualitySha256'],'registrationGeneration':f['registrationGeneration'],'registrationEvidenceFrameSha256':f['frameSha256'],'lensEpoch':f['lensEpoch']}
def input_identity(evidence):
    return {'operation':'native-registration-graph','schema':1,'landmarkIndexSha256':evidence['landmarkIndexSha256'],'referenceDisplayTransformSha256':evidence['referenceDisplayTransformSha256'],'sources':sorted((source_identity(f) for f in evidence['frames']),key=lambda x:x['source'])}
def current_groups(state,allowed=None):
    state=Path(state).resolve();base=state/'calibration';authority=read(state/'camera-calibration-status.json');groups={}
    for source,current in (authority.get('sources') or {}).items():
        if allowed is not None and source not in allowed:continue
        t=current.get('cameraTransform') or {}
        if current.get('validCameraGeometry') is not True or t.get('source')!=source or t.get('registrationSha256')!=current.get('registrationSha256') or t.get('frameSha256')!=current.get('frameSha256'):continue
        try:
            reg=base/f'{source}-registration.json';ref=base/'reference-display-transform.json'
            if sha(reg)!=t['registrationSha256'] or sha(ref)!=t['referenceDisplayTransformSha256']:continue
            rr=read(reg)
            # The existing fixed-lens recorded quality contract is the only
            # admissible input for this adapter. Other camera models remain on
            # their existing authority, without guessed residual conversions.
            if not all(k in rr for k in ('f','k','stretch','cx','cy')):continue
            candidates=[p for p in (base/'correspondence-quality'/f'source-{source}').glob('promoted-*.json') if sha(p)==t['registrationQualitySha256']]
            if len(candidates)!=1:continue
            q=read(candidates[0]);quality=q['quality'];pub=q['publishedRegistration']
            if pub['sha256']!=t['registrationSha256'] or pub['generation']!=t['registrationGeneration'] or quality['landmarkIndexSha256']!=t['sourceLandmarkIndexSha256'] or quality['mapTransformSha256']!=t['referenceDisplayTransformSha256']:continue
            if quality['columns']!=['landmarkId','u','v','heldOutByRule','usedInRefinement','outcome','dxFocalPx','dyFocalPx','bearingErrorDegrees']:continue
            rows=quality['points'];fit=[r for r in rows if r[4]];held=[r for r in rows if r[3]]
            if not fit or not held or any(r[3] or r[6] is None or r[7] is None for r in fit):continue
            ident={'source':source,'registrationSha256':t['registrationSha256'],'registrationQualitySha256':t['registrationQualitySha256'],'registrationGeneration':t['registrationGeneration'],'registrationEvidenceFrameSha256':q['frameSha256'],'lensEpoch':q['lensEpoch']}
            groups.setdefault((t['sourceLandmarkIndexSha256'],t['referenceDisplayTransformSha256']),[]).append(ident)
        except (OSError,ValueError,TypeError,KeyError):continue
    return [{'operation':'native-registration-graph','schema':1,'landmarkIndexSha256':i,'referenceDisplayTransformSha256':r,'sources':sorted(rows,key=lambda x:x['source'])} for (i,r),rows in sorted(groups.items())]
def completed(state,identity):
    root=Path(state)/'calibration/standard-pose-factors'
    for p in root.glob('*/receipt.json'):
        try:
            r=read(p);source=p.parent/'source-factors.json'
            if r['kind']!='native-fixed-reference-registration-candidate' or r['sourceEvidenceSha256']!=sha(source) or p.parent.name!=r['sourceEvidenceSha256'] or r['isAuthoritative'] is not False or r['mapModified'] is not False or r['heldoutNeverUsed'] is not True:continue
            if input_identity(read(source))==identity:return {'receiptSha256':sha(p),'sourceEvidenceSha256':r['sourceEvidenceSha256']}
        except (OSError,ValueError,TypeError,KeyError):continue
    return None
def describe(state,allowed=None):
    result=[]
    for identity in current_groups(state,allowed):
        ready=completed(state,identity)
        result.append({'jobKey':key(identity),'identity':identity,'phase':'native-registration-graph-ready' if ready else 'new-registration-generation-awaiting-native-provider','existingResult':ready,'isAuthoritative':False,'mapModified':False})
    return result
def prepare(state,lens_dir,job_key,output):
    # Recheck the exact accepted group before and after exporting its actual
    # numeric factors. Current observation frames advancing do not change this
    # job: only accepted registration generation/quality/source identity does.
    requests=[j for j in describe(state) if j['jobKey']==job_key]
    if len(requests)!=1:return {'phase':'registration-generation-no-longer-current'}
    request=requests[0]
    if request['existingResult']:return request
    source_names=[s['source'] for s in request['identity']['sources']]
    e=prepare_factors(state,lens_dir,source_names)
    if input_identity(e)!=request['identity'] or not any(i==request['identity'] for i in current_groups(state)):return {'phase':'registration-generation-no-longer-current'}
    p=Path(output).resolve();p.mkdir(parents=True,exist_ok=True)
    f=p/'source-factors.json';put(f,e)
    # The existing typed offload transport can bind this exact job identity
    # and immutable source hash when this operation is supported.
    receipt={**request,'phase':'native-registration-factors-ready','sourceEvidenceSha256':sha(f),'sourceEvidenceFile':'source-factors.json'}
    put(p/'job.json',receipt)
    return receipt
def finish(state,job_dir,receipt):
    d=Path(job_dir);j=read(d/'job.json');e=d/j['sourceEvidenceFile']
    assert j['identity']['operation']=='native-registration-graph' and key(j['identity'])==j['jobKey'] and j['sourceEvidenceSha256']==sha(e) and input_identity(read(e))==j['identity']
    result=ingest(state,e,receipt)
    return {**result,'jobKey':j['jobKey'],'phase':'native-registration-graph-ready','stillCurrent':any(i==j['identity'] for i in current_groups(state)),'isAuthoritative':False,'mapModified':False}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',type=Path,required=True);p.add_argument('--source',action='append');sub=p.add_subparsers(dest='action',required=True);sub.add_parser('describe')
    a=sub.add_parser('prepare');a.add_argument('--lens-dir',type=Path,required=True);a.add_argument('--job-key',required=True);a.add_argument('--out',type=Path,required=True)
    a=sub.add_parser('finish');a.add_argument('--job-dir',type=Path,required=True);a.add_argument('--receipt',type=Path,required=True)
    a=p.parse_args()
    if a.action=='describe':out=describe(a.state,a.source)
    elif a.action=='prepare':out=prepare(a.state,a.lens_dir,a.job_key,a.out)
    else:out=finish(a.state,a.job_dir,a.receipt)
    print(json.dumps(out,separators=(',',':'),allow_nan=False))

