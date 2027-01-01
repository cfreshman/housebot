"""Fixed GTSAM registration graph job for the existing enrolled typed offload.
No listener, credentials, remote commands, raw media, or calibration writes.
"""
from pathlib import Path
import hashlib,json,math,os,re,shutil,subprocess,sys,tempfile,time,zipfile
from native_room_compose_transport import digest_file,verify_member,safe_name,require_digest,require_size,JOB
PHASE='native-registration-graph'
PROVIDER_SHA='a1ab5baebd0905540a0b13521f4e6de78c44bdd6bbaea2c80bb19077cae4d1d9'
IDENTITY_KEYS=('phase','jobId','jobKey','sourceEvidenceSha256','sourceJobSha256','nativeProviderSha256','sourceIdentity')
SOURCE_KEYS={'source','registrationSha256','registrationQualitySha256','registrationGeneration','registrationEvidenceFrameSha256','lensEpoch'}
INPUT={'job.json','source-factors.json'}
RESULT={'receipt.json'}
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):return json.loads(Path(p).read_bytes())
def finite(v):
    if not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v):raise ValueError('invalid numeric factor evidence')
def vector(v,n):
    if not isinstance(v,list) or len(v)!=n:raise ValueError('invalid native factor shape')
    for x in v:finite(x)
def matrix(v,a,b):
    if not isinstance(v,list) or len(v)!=a:raise ValueError('invalid native matrix shape')
    for x in v:vector(x,b)
def identity_from_factors(e):
    return {'operation':PHASE,'schema':1,'landmarkIndexSha256':e['landmarkIndexSha256'],'referenceDisplayTransformSha256':e['referenceDisplayTransformSha256'],'sources':sorted([{'source':f['source'],'registrationSha256':f['registrationSha256'],'registrationQualitySha256':f['registrationQualitySha256'],'registrationGeneration':f['registrationGeneration'],'registrationEvidenceFrameSha256':f['frameSha256'],'lensEpoch':f['lensEpoch']} for f in e['frames']],key=lambda s:s['source'])}
def validate_identity(i):
    if set(i)!={'operation','schema','landmarkIndexSha256','referenceDisplayTransformSha256','sources'} or i['operation']!=PHASE or i['schema']!=1:raise ValueError('invalid native registration identity')
    require_digest(i['landmarkIndexSha256']);require_digest(i['referenceDisplayTransformSha256'])
    names=[]
    for s in i['sources']:
        if set(s)!=SOURCE_KEYS or not re.fullmatch('[A-Za-z0-9_-]{1,80}',s['source']):raise ValueError('invalid admitted source identity')
        for k in ('registrationSha256','registrationQualitySha256','registrationEvidenceFrameSha256'):require_digest(s[k])
        for k in ('registrationGeneration','lensEpoch'):
            if not isinstance(s[k],str) or not s[k]:raise ValueError('missing original source epoch')
        names.append(s['source'])
    if not names or names!=sorted(set(names)):raise ValueError('invalid native source grouping')
def validate_factors(e,identity):
    if set(e)!={'schema','kind','referenceFrame','landmarkIndexSha256','referenceDisplayTransformSha256','metric','units','captureTime','frames'} or e['kind']!='exact-existing-camera-registration-factor-evidence' or e['schema']!=1 or e['metric'] is not False or e['captureTime'] is not None:raise ValueError('unexpected native numeric evidence')
    if e['referenceFrame']!='colmap-landmark-index:'+identity['landmarkIndexSha256'] or identity_from_factors(e)!=identity:raise ValueError('native factor evidence frame mismatch')
    anchors={}
    for f in e['frames']:
        if set(f)!={'source','registrationSha256','registrationQualitySha256','registrationGeneration','frameSha256','frameObservedAt','lensEpoch','focalPx','worldFromCamera','sourceLandmarkIndexSha256','referenceDisplayTransformSha256','conditionalTrainingResidualCovariancePx2','residualReproductionMaxPx','trainingRows','heldoutRows','heldoutSupportThresholdPx','observations'} or f['sourceLandmarkIndexSha256']!=identity['landmarkIndexSha256'] or f['referenceDisplayTransformSha256']!=identity['referenceDisplayTransformSha256']:raise ValueError('unexpected native frame fields')
        matrix(f['worldFromCamera'],4,4);matrix(f['conditionalTrainingResidualCovariancePx2'],2,2)
        finite(f['focalPx']);finite(f['residualReproductionMaxPx']);finite(f['heldoutSupportThresholdPx'])
        if not f['focalPx']>0:raise ValueError('invalid focal')
        train=[];held=[];seen=set()
        for o in f['observations']:
            if set(o)!={'landmarkId','xyz','originalUv','tangentFocalPixels','validLensRay','heldout','usedInRefinement','originalResidualFocalPx','originalOutcome'} or type(o['landmarkId']) is not int or o['landmarkId']<0 or o['landmarkId'] in seen:raise ValueError('invalid actual landmark observation')
            seen.add(o['landmarkId']);vector(o['xyz'],3);vector(o['originalUv'],2);vector(o['tangentFocalPixels'],2)
            if any(type(o[k]) is not bool for k in ('validLensRay','heldout','usedInRefinement')) or o['heldout']==o['usedInRefinement'] or o['heldout']!=(o['landmarkId']%5==0):raise ValueError('factor split differs from original evidence')
            if o['usedInRefinement']:
                if not o['validLensRay']:raise ValueError('invalid original training ray')
                vector(o['originalResidualFocalPx'],2);train.append(o['landmarkId'])
                if o['landmarkId'] in anchors and anchors[o['landmarkId']]!=o['xyz']:raise ValueError('same immutable landmark changed coordinates')
                anchors[o['landmarkId']]=o['xyz']
            else:held.append(o['landmarkId'])
        if len(train)!=f['trainingRows'] or len(held)!=f['heldoutRows'] or not train or not held:raise ValueError('native factor counts differ')
    return anchors
def validate_receipt(r,m,e=None):
    if r['kind']!='native-fixed-reference-registration-candidate' or r['sourceEvidenceSha256']!=m['sourceEvidenceSha256'] or r['nativeSourceSha256']!=m['nativeProviderSha256'] or r['referenceFrame']!='colmap-landmark-index:'+m['sourceIdentity']['landmarkIndexSha256'] or r['landmarkIndexSha256']!=m['sourceIdentity']['landmarkIndexSha256'] or r['referenceDisplayTransformSha256']!=m['sourceIdentity']['referenceDisplayTransformSha256'] or r['isAuthoritative'] is not False or r['mapModified'] is not False or r['metric'] is not False or r['heldoutNeverUsed'] is not True or r['betweenPoseFactors']!=0:raise ValueError('native candidate provenance differs')
    src=sorted([{'source':f['source'],'registrationSha256':f['sourceRegistrationSha256'],'registrationQualitySha256':f['sourceRegistrationQualitySha256'],'registrationGeneration':f['sourceRegistrationGeneration'],'registrationEvidenceFrameSha256':f['sourceFrameSha256'],'lensEpoch':f['lensEpoch']} for f in r['frames']],key=lambda x:x['source'])
    if src!=m['sourceIdentity']['sources'] or r['nativeIncrementalFrames']!=len(src):raise ValueError('native returned source identity differs')
    for f in r['frames']:
        matrix(f['candidateWorldFromCamera'],4,4);matrix(f['conditionalTrainingResidualCovariancePx2'],2,2)
        if f['conditionalLinearizedPoseCovariance'] is not None:matrix(f['conditionalLinearizedPoseCovariance'],6,6)
    if e is not None:
        anchors=validate_factors(e,m['sourceIdentity']);train=[{o['landmarkId'] for o in f['observations'] if o['usedInRefinement']} for f in e['frames']]
        if r['fixedAnchors']!=len(anchors) or r['sharedTrainingLandmarks']!=len(set.intersection(*train)):raise ValueError('native shared factor count differs')
        frames={f['source']:f for f in e['frames']}
        for f in r['frames']:
            s=frames[f['source']]
            if f['trainingFactors']!=s['trainingRows'] or f['heldoutFactorsExcluded']!=s['heldoutRows'] or f['conditionalTrainingResidualCovariancePx2']!=s['conditionalTrainingResidualCovariancePx2']:raise ValueError('returned factor evidence differs')
    return r
def inspect_archive(path,expected=None,result=False):
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        if len(names)!=len(set(names)):raise ValueError('duplicate native registration archive member')
        m=json.loads(z.read('manifest.json'))
        keys=set(IDENTITY_KEYS)|{'files'}|({'bundleSha256'} if result else set())
        if set(m)!=keys or m['phase']!=PHASE or not JOB.fullmatch(m['jobId']) or m['nativeProviderSha256']!=PROVIDER_SHA:raise ValueError('not fixed native registration job')
        for k in ('jobKey','sourceEvidenceSha256','sourceJobSha256','nativeProviderSha256'):require_digest(m[k])
        validate_identity(m['sourceIdentity'])
        if m['jobKey']!=sha(canonical(m['sourceIdentity'])):raise ValueError('registration job key mismatch')
        members=m['files'];declared={safe_name(x['name']) for x in members}
        if len(declared)!=len(members) or set(names)!=declared|{'manifest.json'} or declared!=(RESULT if result else INPUT):raise ValueError('native registration envelope membership mismatch')
        for x in members:verify_member(z,x)
        if expected is not None and any(m[k]!=expected[k] for k in IDENTITY_KEYS):raise ValueError('native registration result identity differs')
        if result:
            require_digest(m['bundleSha256']);validate_receipt(json.loads(z.read('receipt.json')),m)
        else:
            noid={k:v for k,v in m.items() if k!='jobId'}
            if sha(canonical(noid))[:32]!=m['jobId']:raise ValueError('native envelope identity mismatch')
            jbytes=z.read('job.json');ebytes=z.read('source-factors.json')
            if sha(jbytes)!=m['sourceJobSha256'] or sha(ebytes)!=m['sourceEvidenceSha256']:raise ValueError('native source data hash mismatch')
            j=json.loads(jbytes)
            if j['jobKey']!=m['jobKey'] or j['identity']!=m['sourceIdentity'] or j['sourceEvidenceSha256']!=m['sourceEvidenceSha256'] or j['sourceEvidenceFile']!='source-factors.json':raise ValueError('native prepared job descriptor mismatch')
            validate_factors(json.loads(ebytes),m['sourceIdentity'])
    return m
def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.native-registration-',dir=path.parent) as td:
        temp=Path(td)/'status.json';temp.write_bytes(canonical(value));temp.replace(path)
def package(job_dir,out):
    root=Path(job_dir).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    j=read(root/'job.json');e=root/'source-factors.json'
    if j['sourceEvidenceSha256']!=digest_file(e) or j['identity']['operation']!=PHASE:raise ValueError('native prepared observation changed')
    files={'job.json':root/'job.json','source-factors.json':e}
    m={'phase':PHASE,'jobKey':j['jobKey'],'sourceEvidenceSha256':digest_file(e),'sourceJobSha256':digest_file(files['job.json']),'nativeProviderSha256':PROVIDER_SHA,'sourceIdentity':j['identity'],'files':[{'name':n,'sha256':digest_file(p),'bytes':p.stat().st_size} for n,p in files.items()]}
    m['jobId']=sha(canonical(m))[:32];bundle=out/(m['jobId']+'.zip')
    if bundle.exists():
        if inspect_archive(bundle)!=m:raise ValueError('immutable native job changed')
        return bundle
    with tempfile.TemporaryDirectory(prefix='.native-registration-request-',dir=out) as td:
        p=Path(td)/'request.zip'
        with zipfile.ZipFile(p,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
            for n,f in files.items():z.write(f,n)
            z.writestr('manifest.json',canonical(m))
        inspect_archive(p);p.rename(bundle)
    return bundle
def run_fixed_native(bundle,m,spool,provider):
    bundle=Path(bundle);m=inspect_archive(bundle,m);spool=Path(spool);work=spool/m['jobId'];work.mkdir(parents=True,exist_ok=True);result=work/'result.zip'
    if result.is_file():
        r=inspect_archive(result,m,result=True)
        if r['bundleSha256']!=digest_file(bundle):raise ValueError('cached native registration output differs')
        return result
    for k in ('python','script','pythonPath'):
        p=Path(provider[k])
        if not p.is_absolute() or not p.exists():raise ValueError('fixed enrolled GTSAM provider unavailable')
    if provider['sha256']!=m['nativeProviderSha256'] or digest_file(provider['script'])!=provider['sha256']:raise ValueError('fixed enrolled GTSAM provider differs')
    # Packet never supplies paths or commands; local immutable data files only.
    with tempfile.TemporaryDirectory(prefix='.native-registration-work-',dir=work) as td:
        d=Path(td);source=d/'source-factors.json';native_result=d/'receipt.json'
        with zipfile.ZipFile(bundle) as z:source.write_bytes(z.read('source-factors.json'))
        env=dict(os.environ);env['PYTHONPATH']=str(provider['pythonPath'])
        subprocess.run([str(provider['python']),'-B',str(provider['script']),'--input',str(source),'--out',str(native_result)],check=True,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        r=read(native_result);validate_receipt(r,m,read(source))
        result_m={k:m[k] for k in IDENTITY_KEYS};result_m.update(bundleSha256=digest_file(bundle),files=[{'name':'receipt.json','sha256':digest_file(native_result),'bytes':native_result.stat().st_size}])
        temp=d/'result.zip'
        with zipfile.ZipFile(temp,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:z.write(native_result,'receipt.json');z.writestr('manifest.json',canonical(result_m))
        inspect_archive(temp,m,result=True);temp.rename(result)
    return result
def helpers():
    # Actual installed H/research/native-camera-stage -> sibling GTSAM module.
    p=Path(__file__).resolve().parent.parent/'gtsam-provider'
    if str(p) not in sys.path:sys.path.insert(0,str(p))
    import refresh_camera_job as refresh
    return refresh
def pending_jobs(state_root):
    root=Path(state_root).resolve()/'calibration/standard-pose-factors/offload-jobs';out=[]
    for p in root.glob('*/queue.json'):
        try:
            m=read(p)
            if m['phase']==PHASE and m['state'] in ('queued','awaiting-enrolled-worker'):out.append((m['created'],p,m))
        except (OSError,ValueError,KeyError):continue
    return sorted(out,key=lambda v:v[0])
def enqueue(state_root,job_dir,replay_only=False):
    state=Path(state_root).resolve();root=state/'calibration/standard-pose-factors/offload-jobs';job_dir=Path(job_dir).resolve()
    # Trusted local producer stages job bytes into an immutable owned job directory.
    root.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root,prefix='.registration-pack-') as td:
        b=package(job_dir,Path(td));m=inspect_archive(b);d=root/m['jobId'];d.mkdir(exist_ok=True);bundle=d/b.name;queue=d/'queue.json'
        if not bundle.exists():shutil.copyfile(b,bundle)
        if digest_file(bundle)!=digest_file(b):raise ValueError('immutable queued registration differs')
        if queue.exists():
            old=read(queue)
            if old['bundleSha256']!=digest_file(bundle) or old['replayOnly']!=replay_only:raise ValueError('existing native job differs')
            return queue
        atomic_json(queue,{'phase':PHASE,'state':'queued','jobId':m['jobId'],'jobKey':m['jobKey'],'bundleName':bundle.name,'bundleSha256':digest_file(bundle),'bundleBytes':bundle.stat().st_size,'created':time.time(),'replayOnly':bool(replay_only)})
        return queue
def same_numeric(a,b):
    # Same source/executable real retained replay: compare all non-runtime
    # numerical evidence, retain original immutable receipt regardless.
    if isinstance(a,dict) and isinstance(b,dict):
        skip={'elapsedSeconds','maxRssMiB','nativeUpdateSeconds'}
        return set(a)-skip==set(b)-skip and all(same_numeric(a[k],b[k]) for k in a if k not in skip)
    if isinstance(a,list) and isinstance(b,list):return len(a)==len(b) and all(same_numeric(x,y) for x,y in zip(a,b))
    if type(a) in (float,int) and type(b) in (float,int):return math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-10)
    return a==b
def dispatch_one(state_root,descriptor_path,descriptor,serve,dry_run=False):
    state=Path(state_root).resolve();p=Path(descriptor_path).resolve();root=state/'calibration/standard-pose-factors/offload-jobs'
    if not p.is_relative_to(root) or p.name!='queue.json':raise ValueError('native registration queue leaves own root')
    d=p.parent;m=descriptor;bundle=d/m['bundleName']
    if bundle.parent!=d or digest_file(bundle)!=m['bundleSha256'] or bundle.stat().st_size!=m['bundleBytes']:raise ValueError('queued registration artifact changed')
    offer=inspect_archive(bundle)
    if offer['jobId']!=m['jobId'] or offer['jobKey']!=m['jobKey']:raise ValueError('queued registration identity changed')
    refresh=helpers()
    if not m['replayOnly'] and not any(x==offer['sourceIdentity'] for x in refresh.current_groups(state)):
        if not dry_run:m.update(state='registration-generation-superseded');atomic_json(p,m)
        return {'state':'registration-generation-superseded','jobId':m['jobId']}
    if dry_run:return {'state':'would-dispatch-native-registration-graph','jobId':m['jobId']}
    packet=serve(bundle)
    if not packet:
        m.update(state='awaiting-enrolled-worker',lastAttempt=time.time());atomic_json(p,m)
        return {'state':m['state'],'jobId':m['jobId']}
    r=packet['result']
    if r['state']!='native-registration-graph-candidate-ready':raise ValueError('unexpected fixed native registration result')
    artifact=Path(r['archive']).resolve()
    if not artifact.is_relative_to(d) or digest_file(artifact)!=r['archiveSha256'] or artifact.stat().st_size!=r['archiveBytes']:raise ValueError('native registration returned archive differs')
    returned=inspect_archive(artifact,offer,result=True)
    if returned['bundleSha256']!=digest_file(bundle):raise ValueError('native result source bundle mismatch')
    with tempfile.TemporaryDirectory(prefix='.registration-import-',dir=d) as td:
        temp=Path(td)
        with zipfile.ZipFile(bundle) as z:
            for n in INPUT:(temp/n).write_bytes(z.read(n))
        with zipfile.ZipFile(artifact) as z:(temp/'receipt.json').write_bytes(z.read('receipt.json'))
        e=read(temp/'source-factors.json');native=read(temp/'receipt.json');validate_receipt(native,offer,e)
        existing=state/'calibration/standard-pose-factors'/offer['sourceEvidenceSha256']/'receipt.json'
        if existing.is_file():
            if not same_numeric(read(existing),native):raise ValueError('replayed native numerical candidate differs from immutable existing evidence')
            result={'receiptSha256':digest_file(existing),'sourceEvidenceSha256':offer['sourceEvidenceSha256'],'jobKey':offer['jobKey'],'phase':'native-registration-graph-ready','stillCurrent':any(x==offer['sourceIdentity'] for x in refresh.current_groups(state)),'isAuthoritative':False,'mapModified':False,'reusedExistingReceipt':True}
        else:result=refresh.finish(state,temp,temp/'receipt.json')
    m.update(state='native-registration-graph-candidate-ready',lastAttempt=time.time(),result=result,returnedArchiveSha256=digest_file(artifact));atomic_json(p,m)
    return {'state':m['state'],'jobId':m['jobId'],**result}
def dispatch_pending(state_root,serve,dry_run=False):
    state=Path(state_root).resolve();config=state/'calibration/native-registration-graph-offload-provider.json'
    if not config.is_file():return None
    provider=read(config)
    if provider.get('kind')!='existing-enrolled-calibration-worker' or provider.get('enabled') is not True or provider.get('nativeProviderSha256')!=PROVIDER_SHA:return None
    existing=pending_jobs(state)
    if existing:
        _,p,m=existing[0];return dispatch_one(state,p,m,serve,dry_run)
    refresh=helpers()
    pending=[j for j in refresh.describe(state) if j['phase']=='new-registration-generation-awaiting-native-provider']
    if not pending:return None
    j=pending[0]
    if dry_run:return {'state':'would-prepare-native-registration-graph','jobKey':j['jobKey']}
    # Existing scheduled coordinator owns priority/admission. One actual new
    # accepted source group only; no separate polling/service.
    home=Path(__file__).resolve().parents[2];lens=home/'src/housebot/world';root=state/'calibration/standard-pose-factors/offload-jobs';root.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.registration-prepare-',dir=root) as td:
        result=refresh.prepare(state,lens,j['jobKey'],Path(td))
        if result['phase']!='native-registration-factors-ready':return {'state':result['phase'],'jobKey':j['jobKey']}
        p=enqueue(state,Path(td))
    return dispatch_one(state,p,read(p),serve,dry_run)

