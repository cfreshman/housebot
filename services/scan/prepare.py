"""Build an independent local SfM candidate from completed phone scan views.
IMU orientation proposes additional loop matches; image-based geometric verification,
not IMU similarity, determines acceptance. Never overwrite the currently live map."""
import argparse,hashlib,json,os,re,shutil,sqlite3,subprocess,time
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from inertial_scan import align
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
