"""Build an independent local SfM candidate from completed phone scan views.
IMU orientation proposes additional loop matches; image-based geometric verification,
not IMU similarity, determines acceptance. Never overwrite the currently live map."""
import argparse,hashlib,json,os,re,shutil,sqlite3,subprocess,time
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from inertial_scan import align
B=Path(__file__).resolve().parents[1]/'state'/'reconstruction'/'colmap'
# parents[1] = research; resolve repo from containing module
B=Path(__file__).resolve().parents[2]/'state'/'reconstruction'/'colmap'
EXE=B/'version-4.2.1'/'bin'/'colmap.exe'
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for data in iter(lambda:f.read(1024*1024),b''):h.update(data)
    return h.hexdigest()
def put(p,obj):
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(obj,indent=2,allow_nan=False));tmp.replace(p)
def read(p):return json.loads(p.read_bytes())
def prepare(folder):
    selection=read(folder/'reconstruction'/'selection.json')
    session=read(folder/'session.json')
    assert selection['summary']['complete'] and session['phase']=='saved'
    assert selection['summary']['sourceBytes']==session['bytes']
    root=folder/'reconstruction'/'sfm';root.mkdir(exist_ok=True)
    images=root/'images';images.mkdir(exist_ok=True)
    inertial=align(folder);by={r['pts']:r for r in inertial['views']}
    frames=[]
    for k in selection['keyframes']:
        source=folder/'reconstruction'/k['path'];assert source.resolve().parent==(folder/'reconstruction'/'frames').resolve()
        assert sha(source)==k['imageSha']
        target=images/source.name
        if not target.exists():shutil.copy2(source,target)
        assert sha(target)==k['imageSha']
        frames.append(dict(name=target.name,videoSeconds=k['videoSeconds'],pts=k['pts'],sha=k['imageSha'],imu=by.get(k['pts'])))
    assert len(frames)>1
    # Additional candidate pairs are selected by orientation similarity independent of
    # world heading. Long temporal gaps and numerical limits avoid huge match lists.
    pairs=set()
    for i,x in enumerate(frames):
        if not x['imu']:continue
        a=Rotation.from_quat(x['imu']['rotationXYZW']);possible=[]
        for j,y in enumerate(frames):
            if abs(i-j)<=16 or abs(x['videoSeconds']-y['videoSeconds'])<10 or not y['imu']:continue
            angle=mathdeg((a.inv()*Rotation.from_quat(y['imu']['rotationXYZW'])).magnitude())
            if angle<18:possible.append((angle,j))
        for _,j in sorted(possible)[:3]:pairs.add(tuple(sorted((x['name'],frames[j]['name']))))
    (root/'imu-pairs.txt').write_text(''.join(a+' '+b+'\n' for a,b in sorted(pairs)))
    put(root/'capture-manifest.json',dict(sessionHash=sha(folder/'session.json'),frames=frames,imuPairCount=len(pairs),timingVerified=False))
    return root,frames,len(pairs)
def mathdeg(x):return float(np.degrees(x))
def counts(db):
    with sqlite3.connect(db) as c:
        return c.execute('select count(*) from two_view_geometries where rows>0').fetchone()[0]
def stage(root,name,args):
    # Stages use one background-priority subprocess. Map stays available.
    log=root/(name+'.log')
    with log.open('w',encoding='utf8') as f:
        p=subprocess.Popen([str(EXE),*map(str,args)],cwd=EXE.parent,stdout=f,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
        put(root/'status.json',dict(phase=name,pid=p.pid,startedAt=time.time()))
        rc=p.wait()
    if rc:raise RuntimeError(f'{name} exited {rc}')
def run(folder,threads=2,resume_gpu=False):
    if resume_gpu:
        root=folder/'reconstruction'/'sfm';manifest=read(root/'capture-manifest.json')
        frames=manifest['frames'];npairs=manifest['imuPairCount']
        db=root/'database.db'
        assert manifest['sessionHash']==sha(folder/'session.json')
        status=read(root/'status.json')
        assert status['phase']=='incomplete' and 'sequential-matching' in status.get('error','')
        with sqlite3.connect(db) as src:
            assert src.execute('pragma quick_check').fetchone()[0]=='ok'
            assert src.execute('select count(*) from descriptors where rows>0').fetchone()[0]==len(frames)
            backup=root/'database.before-gpu.db'
            if backup.exists():raise RuntimeError('GPU continuation backup already exists')
            with sqlite3.connect(backup) as dst:src.backup(dst)
    else:
        root,frames,npairs=prepare(folder)
        db=root/'database.db'
        if db.exists():raise RuntimeError('Candidate already started; inspect its stage status, do not overwrite')
    sparse=root/'sparse';sparse.mkdir(exist_ok=True)
    gpu='1' if resume_gpu else '0'
    maximum=['--FeatureMatching.max_num_matches','4096'] if resume_gpu else []
    try:
        if not resume_gpu:
            stage(root,'features',['feature_extractor','--database_path',db,'--image_path',root/'images','--ImageReader.single_camera','1','--ImageReader.camera_model','SIMPLE_RADIAL','--FeatureExtraction.use_gpu','0','--FeatureExtraction.max_image_size','2400','--SiftExtraction.max_num_features','8192','--FeatureExtraction.num_threads',threads])
        stage(root,'gpu-sequential-matching' if resume_gpu else 'sequential-matching',['sequential_matcher','--database_path',db,'--FeatureMatching.use_gpu',gpu,*maximum,'--FeatureMatching.guided_matching','1','--FeatureMatching.num_threads',threads,'--SequentialMatching.overlap','16','--SequentialMatching.quadratic_overlap','1','--SequentialMatching.loop_detection','0','--SequentialMatching.num_threads',threads])
        prior=counts(db)
        if npairs:
            stage(root,'imu-loop-matching',['matches_importer','--database_path',db,'--match_list_path',root/'imu-pairs.txt','--match_type','pairs','--FeatureMatching.use_gpu',gpu,*maximum,'--FeatureMatching.guided_matching','1','--FeatureMatching.num_threads',threads])
        later=counts(db)
        put(root/'match-quality.json',dict(geometricallyVerifiedPairsBefore=prior,geometricallyVerifiedPairsAfter=later,imuCandidatePairs=npairs,newVerifiedPairs=later-prior))
        stage(root,'mapping',['mapper','--database_path',db,'--image_path',root/'images','--output_path',sparse,'--Mapper.num_threads',threads,'--Mapper.min_model_size','12','--Mapper.multiple_models','1','--Mapper.ba_refine_focal_length','1','--Mapper.ba_refine_extra_params','1','--Mapper.ba_use_gpu','0'])
        models=[]
        for m in sparse.iterdir():
            if not (m/'images.bin').is_file():continue
            exp=root/'exports'/m.name;exp.mkdir(parents=True,exist_ok=True)
            stage(root,'export-'+m.name,['model_converter','--input_path',m,'--output_path',exp,'--output_type','TXT'])
            lines=[l for l in (exp/'images.txt').read_text().splitlines() if not l.startswith('#')]
            points=sum(bool(l.strip()) and not l.startswith('#') for l in (exp/'points3D.txt').read_text().splitlines())
            models.append(dict(model=m.name,registeredImages=len(lines)//2,points=points))
        put(root/'status.json',dict(phase='candidate-done',models=models,frames=len(frames),matchQuality=read(root/'match-quality.json'),mapModified=False))
        from align_candidate import run as align_new_map
        align_new_map(folder)
        from room_mic_chirps import run as correlate_room_mics
        if not (folder/'reconstruction'/'room-mic-chirp-check.json').exists():correlate_room_mics(folder)
    except Exception as e:
        put(root/'status.json',dict(phase='incomplete',error=str(e),mapModified=False));raise
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('folder',type=Path);p.add_argument('--prepare',action='store_true');p.add_argument('--threads',type=int,default=2);p.add_argument('--resume-gpu',action='store_true');a=p.parse_args()
    if a.prepare:
        root,frames,n=prepare(a.folder);print(json.dumps(dict(frames=len(frames),imuPairs=n,root=str(root))))
    else:run(a.folder,a.threads,a.resume_gpu)
