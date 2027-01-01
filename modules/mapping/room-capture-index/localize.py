"""Portable COLMAP text + feature database localization. Geometry stays in the map's units."""
from pathlib import Path
import sqlite3,sys,json,time,math,hashlib
import numpy as np,cv2
from scipy.spatial.transform import Rotation
cv2.setNumThreads(1)
# Standard COLMAP pose provider is optional on hosts where the native
# package is available. Existing OpenCV path remains for other hardware.
native_pose=None
try:
    import native_absolute_pose as native_pose
except ImportError:
    import os
    package_dir=Path(os.environ.get('HOUSEBOT_PYCOLMAP_DEPS',str(Path(__file__).resolve().parent.parent/'standard-localization-stage/deps')))
    if package_dir.is_dir():
        sys.path.append(str(package_dir))
        try:import native_absolute_pose as native_pose
        except ImportError:pass
def read_rows(path):return [a for a in path.read_text().splitlines() if not a.startswith('#')]
def rootsift(d):
 d=d.astype(np.float32);return np.sqrt(np.maximum(d,0)/np.maximum(d.sum(1,keepdims=True),1e-8))
def native_sift_l2(d):
 # COLMAP default SIFT stores quantized L1_ROOT descriptors. Do not apply RootSIFT twice.
 d=d.astype(np.float32);return d/np.maximum(np.linalg.norm(d,axis=1,keepdims=True),1e-8)
class Map:
 def __init__(self,root):
    self.root=Path(root);self.model=self.root/'exports'/'0'
    self.db=sqlite3.connect((self.root/'database.db').resolve().as_uri()+'?mode=ro',uri=True)
    self.images={}
    lines=read_rows(self.model/'images.txt')
    for l,z in zip(lines[::2],lines[1::2]):
        p=l.split();idx=int(p[0]);name=p[-1]
        assert self.db.execute('select name from images where image_id=?',(idx,)).fetchone()[0]==name
        mat=Rotation.from_quat(np.array(p[1:5],float)[[1,2,3,0]]).as_matrix()
        self.images[idx]=dict(name=name,points=np.fromstring(z,sep=' ').reshape(-1,3)[:,2].astype(np.int64),
                          R=mat,C=-mat.T@np.array(p[5:8],float),camera=int(p[8]))
    self.points={}
    for l in read_rows(self.model/'points3D.txt'):
        p=l.split()
        if float(p[7])<2. and len(p[8:])>=6:self.points[int(p[0])]=np.array(p[1:4],float)
    self.cameras={}
    for l in read_rows(self.model/'cameras.txt'):
        row=l.split(); self.cameras[int(row[0])]=row[1:]
 def features(self,idx):
    def v(tb,dtype):
        n,m,raw=self.db.execute('select rows,cols,data from '+tb+' where image_id=?',(idx,)).fetchone()
        return np.frombuffer(raw,dtype).reshape(n,m)
    return v('keypoints',np.float32)[:,:2].copy(),v('descriptors',np.uint8)
 def index(self,exclude=()):
    ds=[];ids=[];used=[]
    for i,img in self.images.items():
        if i in exclude:continue
        uv,d=self.features(i);p=img['points'];assert len(p)==len(d)
        g=np.asarray([x in self.points for x in p],bool)
        ids.extend(p[g]);ds.append(d[g]);used.append(i)
    assert not set(used)&set(exclude)
    self.ids=np.array(ids);self.matcher=cv2.FlannBasedMatcher(dict(algorithm=1,trees=4),dict(checks=80))
    self.matcher.add([native_sift_l2(np.concatenate(ds))]);self.matcher.train()
 def solve(self,uv,d,K,dist,size,native_query=False):
    if len(d)<12:return None
    unique={}
    for ms in self.matcher.knnMatch(native_sift_l2(d) if native_query else rootsift(d),k=7):
        a=ms[0];pid=self.ids[a.trainIdx]
        b=next((b for b in ms[1:] if self.ids[b.trainIdx]!=pid),None)
        if b is not None and a.distance<.82*b.distance and (pid not in unique or a.distance<unique[pid].distance):unique[pid]=a
    if len(unique)<12:return None
    X=np.array([self.points[k] for k in unique]);u=np.array([uv[a.queryIdx] for a in unique.values()],float)
    # Only training matches participate in PnP and refinement.
    train=np.random.default_rng(20261231).permutation(len(X))
    test=train[::4];train=np.delete(train,np.arange(0,len(train),4));tol=max(size)*.004
    if native_pose is not None:
        # Preserve the existing pre-fit correspondence split and acceptance gate.
        return native_pose.solve(X,u,K,dist,size,train,test,tol)
    inferred=K is None
    if inferred:
        from scipy.optimize import least_squares
        cx,cy=np.array(size)*.5
        def intrinsic(f):return np.array([[f,0.,cx],[0.,f,cy],[0.,0.,1.]])
        def radial(k):return np.array([k,0.,0.,0.])
        candidates=[]
        # Only training correspondences select a focal basin and fit the radial term.
        for scale in [.40,.55,.70,.85,1.,1.25,1.55]:
            f=scale*max(size);probe=intrinsic(f)
            ok,r,t,ind=cv2.solvePnPRansac(X[train],u[train],probe,radial(0.),iterationsCount=450,confidence=.999,reprojectionError=tol,flags=cv2.SOLVEPNP_EPNP)
            if ok and len(ind)>=8:candidates.append((len(ind),f,r,t,train[ind.ravel()]))
        if not candidates:return None
        _,f,r,t,mask=max(candidates,key=lambda x:x[0])
        def residual(b):
            xy=cv2.projectPoints(X[mask],b[:3],b[3:6],intrinsic(b[6]),radial(b[7]))[0][:,0]
            return (xy-u[mask]).ravel()
        low=np.r_[np.full(6,-np.inf),.25*max(size),-.40]
        high=np.r_[np.full(6,np.inf),2.6*max(size),.40]
        fit=least_squares(residual,np.r_[r.ravel(),t.ravel(),f,0.],bounds=(low,high),loss='soft_l1',f_scale=1.5,max_nfev=45)
        K=intrinsic(fit.x[6]);dist=radial(fit.x[7])
    ok,r,t,ind=cv2.solvePnPRansac(X[train],u[train],K,dist,iterationsCount=800,confidence=.999,reprojectionError=tol,flags=cv2.SOLVEPNP_EPNP)
    if not ok or len(ind)<6:return None
    selected=train[ind.ravel()]
    r,t=cv2.solvePnPRefineLM(X[selected],u[selected],K,dist,r,t)
    R=cv2.Rodrigues(r)[0];C=(-R.T@t).ravel()
    pts,Jac=cv2.projectPoints(X,r,t,K,dist)
    e=np.linalg.norm(pts[:,0]-u,axis=1);pos=((X-C)@R.T)[:,2]>0
    inTest=test[(e[test]<=tol)&pos[test]]
    cells=len(set(map(tuple,np.floor(u[inTest]/size*[4,3]))))
    # Conditional scatter under deterministic training-match resamples. Does not include map scale, model or lens error.
    scatter=[]
    if len(selected)>=10:
        rng=np.random.default_rng(316)
        for j in range(16):
            w=rng.choice(selected,len(selected),replace=True)
            dr,dt=cv2.solvePnPRefineLM(X[w],u[w],K,dist,r.copy(),t.copy())
            scatter.append(np.linalg.norm((-cv2.Rodrigues(dr)[0].T@dt).ravel()-C))
    verified=len(inTest)>=6 and len(inTest)*2>=len(test) and cells>=3 and len(selected)>=12
    return dict(focalPx=float(K[0,0]),radial=float(dist[0]),estimatedLens=inferred,xyz=C.tolist(),rotation=R.tolist(),matches=len(X),trainingInliers=len(selected),testCount=len(test),
      testInliers=len(inTest),heldoutRegions=cells,allTestMedianPx=float(np.median(e[test])),conditionalScatter90=float(np.percentile(scatter,90)) if scatter else None,
      accepted=bool(verified),units='COLMAP map units')
 def lens(self,idx):
    a=self.cameras[self.images[idx]['camera']];assert a[0]=='SIMPLE_RADIAL'
    w,h,f,x,y,k=map(float,a[1:])
    return np.array([[f,0,x],[0,f,y],[0,0,1]]),np.array([k,0,0,0]),(w,h)
def test(root):
 cv2.setRNGSeed(501)
 m=Map(root);ids=sorted(m.images,key=lambda i:m.images[i]['name'])
 test=ids[4::10];m.index(test)
 proof=[]
 for i in test:
    resp=m.solve(*m.features(i),*m.lens(i),native_query=True);src=m.images[i]
    if resp:
        err=np.linalg.norm(np.array(resp['xyz'])-src['C'])
        angular=np.rad2deg(Rotation.from_matrix(np.array(resp['rotation'])@src['R'].T).magnitude())
        resp.update(translationError=float(err),degrees=float(angular))
    proof.append(dict(name=src['name'],result=resp))
    print(src['name'],resp and (resp['accepted'],resp['testInliers'],round(err,5),round(angular,3)),flush=True)
 out=dict(features=len(m.ids),mapImages=len(ids),excluded=len(test),heldoutFeaturesOnly=True,independentMap=False,rows=proof)
 Path(__file__).with_name('pose-check.json').write_text(json.dumps(out,indent=2))
if __name__=='__main__':test(sys.argv[1])

