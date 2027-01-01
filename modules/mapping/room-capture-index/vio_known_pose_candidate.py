"""Use the published COLMAP known-pose triangulation pipeline with camera poses
from the actual published VIO engine. The VIO scale is a candidate until
independent geometric checks pass; no live map modifications."""
import bisect,json,math,sqlite3,sys,time
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from sfm_candidate import stage,put,read
def run(folder):
    r=folder/'reconstruction';vr=r/'visloc-replay'/'poses-87s.json'
    while not vr.exists():
        if (r/'visloc-replay'/'replay-full.err').is_file() and (r/'visloc-replay'/'replay-full.err').stat().st_size>4000:raise RuntimeError('VIO failed; inspect result')
        time.sleep(10)
    # Keep the image database independent; prefer the added verified visual loop
    # matches when the published vocabulary refinement has finished.
    base=r/'sfm';vocab=r/'sfm-vocab'
    for _ in range(180):
        if not (vocab/'status.json').exists():break
        s=read(vocab/'status.json')
        if s['phase']=='candidate-done':base=vocab;break
        if s['phase']=='incomplete':break
        time.sleep(10)
    root=r/'vio-triangulated';root.mkdir(exist_ok=False);model=root/'known-poses';model.mkdir();out=root/'sparse';out.mkdir()
    db=root/'database.db'
    with sqlite3.connect('file:'+base.joinpath('database.db').as_posix()+'?mode=ro',uri=True) as src,sqlite3.connect(db) as dst:src.backup(dst)
    # Actual camera intrinsics from the strongest independent SfM model.
    models=sorted(read(base/'status.json')['models'],key=lambda q:q['registeredImages'],reverse=True)
    if not models:raise ValueError('No calibrated visual model')
    cams=(base/'exports'/models[0]['model']/'cameras.txt').read_text()
    (model/'cameras.txt').write_text(cams);camera_id=int(next(l.split()[0] for l in cams.splitlines() if l and not l.startswith('#')))
    with sqlite3.connect(db) as c:
        db_images=dict(c.execute('select name,image_id from images'))
        cam_count=c.execute('select count(*) from cameras').fetchone()[0]
    assert cam_count==1
    sel=read(r/'selection.json')['keyframes'];v=read(vr);pp=v['poses']
    poses=[p for p in pp if p['status']=='track' and p['connected']>0 and all(math.isfinite(x) for x in p['camera'])]
    times=[p['tNs']/1e9 for p in poses];assert len(times)>10
    lines=[];centers=[]
    # Browser VIO sees portrait; original encoded keyframes are rotated -90 by
    # their display matrix. Camera-coordinate transform between the rasters.
    portrait_from_raw=Rotation.from_euler('z',90,degrees=True).as_matrix()
    for f in sel:
        name=Path(f['path']).name;t=f['videoSeconds']-.025
        i=bisect.bisect_left(times,t);poss=[j for j in (i-1,i) if 0<=j<len(times)]
        if not poss:continue
        k=min(poss,key=lambda j:abs(times[j]-t))
        if abs(times[k]-t)>.04:continue
        u=poses[k];q=np.array(u['camera'][:4]);world_from_portrait=Rotation.from_quat(q[[1,2,3,0]]).as_matrix()
        C=np.array(u['camera'][4:]);Rcw=(world_from_portrait@portrait_from_raw).T;T=-Rcw@C
        qu=Rotation.from_matrix(Rcw).as_quat();wxyz=qu[[3,0,1,2]]
        assert name in db_images
        lines.append(' '.join(map(str,[db_images[name],*wxyz,*T,camera_id,name]))+'\n\n');centers.append({'name':name,'time':f['videoSeconds'],'center':C.tolist(),'connected':u['connected']})
    if len(lines)<20:raise ValueError('Insufficient valid VIO keyframe poses')
    (model/'images.txt').write_text(''.join(lines));(model/'points3D.txt').write_text('')
    put(root/'pose-input.json',dict(frames=len(lines),sourceVioResets=v['summary']['resets'],cameraIntrinsicsSource=base.name,metricVerified=False,centers=centers,coordinateNote='VIO world frame; device prior and time calibration not absolute ground truth'))
    try:
        stage(root,'known-pose-triangulation',['point_triangulator','--database_path',db,'--image_path',r/'sfm'/'images','--input_path',model,'--output_path',out,'--Mapper.num_threads','2','--Mapper.ba_refine_focal_length','0','--Mapper.ba_refine_extra_params','0'])
        exp=root/'export';exp.mkdir()
        stage(root,'export',['model_converter','--input_path',out,'--output_path',exp,'--output_type','TXT'])
        points=[l.split() for l in (exp/'points3D.txt').read_text().splitlines() if l and not l.startswith('#')]
        errs=[float(v[7]) for v in points]
        put(root/'status.json',dict(phase='candidate-done',inputViews=len(lines),points=len(points),medianReprojectionPx=float(np.median(errs)) if errs else None,metricVerified=False,mapModified=False))
    except Exception as e:put(root/'status.json',dict(phase='incomplete',reason=str(e),mapModified=False));raise
if __name__=='__main__':run(Path(sys.argv[1]))
