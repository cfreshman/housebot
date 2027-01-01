"""Register new independent scan into the shared map frame using matching
physical camera views. Temporal groups are held out; report residuals before
any new candidate geometry is eligible for integration."""
import itertools,json,math,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.spatial.distance import pdist
def read(p):return json.loads(p.read_bytes())
def put(p,obj):
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(obj,allow_nan=False,indent=2));tmp.replace(p)
def poses(path):
    lines=[l for l in path.read_text().splitlines() if not l.startswith('#')]
    out={}
    for line in lines[::2]:
        t=line.split(maxsplit=9)
        if len(t)<10:continue
        q=np.array(t[1:5],float);R=Rotation.from_quat(q[[1,2,3,0]]).as_matrix();T=np.array(t[5:8],float)
        out[t[9]]=(R,-R.T@T)
    return out
def sim3(x,y):
    if len(x)<3:raise ValueError('three or more corresponding centers needed')
    xc=x-x.mean(0);yc=y-y.mean(0)
    if np.linalg.matrix_rank(xc,tol=1e-6)<2:raise ValueError('collinear centers')
    u,d,vt=np.linalg.svd(yc.T@xc);D=np.diag([1,1,np.linalg.det(u@vt)])
    Q=u@D@vt;s=float(np.trace(np.diag(d)@D)/np.sum(xc*xc));t=y.mean(0)-s*Q@x.mean(0)
    if not s>0:raise ValueError('nonpositive scale')
    return s,Q,t
def error(m,x,y,rx,ry):
    s,Q,t=m;delta=np.linalg.norm(s*x@Q.T+t-y,axis=1)
    angle=np.degrees(Rotation.from_matrix((rx@Q.T)@np.transpose(ry,(0,2,1))).magnitude())
    return delta,angle
def fit(x,y,rx,ry,sigma):
    span=float(np.median(pdist(y)));tol=max(.025*span,3*float(np.median(sigma)))
    if not span>0:return None
    best=None
    combinations=math.comb(len(x),3)
    ids_list=itertools.combinations(range(len(x)),3) if combinations<=1024 else [np.random.default_rng(i).choice(len(x),3,replace=False) for i in range(1024)]
    for ids in ids_list:
        try:m=sim3(x[list(ids)],y[list(ids)])
        except ValueError:continue
        r,a=error(m,x,y,rx,ry);ok=(r<tol)&(a<12)
        score=(int(ok.sum()),-float(np.median(r[ok])) if ok.any() else -1e9)
        if best is None or score>best[0]:best=(score,m,ok)
    if best is None or best[0][0]<3:return None
    ok=best[2];m=sim3(x[ok],y[ok]);return m,tol,ok
def validate(x,y,rx,ry,sigma,groups):
    results=[]
    for group in sorted(set(groups)):
        test=groups==group;train=~test
        if train.sum()<4 or not test.any():continue
        f=fit(x[train],y[train],rx[train],ry[train],sigma[train])
        if f is None:continue
        m,tol,ok=f;r,a=error(m,x[test],y[test],rx[test],ry[test])
        results.append(dict(group=int(group),testViews=int(test.sum()),trainInliers=int(ok.sum()),positionMedian=float(np.median(r)),positionMax=float(r.max()),rotationMedianDegrees=float(np.median(a)),rotationMaxDegrees=float(a.max()),tolerance=float(tol),accepted=bool(np.median(r)<tol and np.median(a)<8 and r.max()<2*tol and a.max()<15)))
    f=fit(x,y,rx,ry,sigma)
    if f is None:return {'status':'unresolved-alignment','holdouts':results}
    m,tol,ok=f; r,a=error(m,x,y,rx,ry)
    accepted=len(results)>=2 and all(q['accepted'] for q in results) and ok.sum()>=max(6,.7*len(x))
    s,Q,t=m
    return dict(status='validated-candidate' if accepted else 'provisional-alignment',accepted=bool(accepted),inliers=int(ok.sum()),paired=len(x),scale=s,rotation=Q.tolist(),translation=t.tolist(),positionMedian=float(np.median(r)),rotationMedianDegrees=float(np.median(a)),holdouts=results,metricScaleVerified=False)
def run(folder):
    r=folder/'reconstruction';root=r/'sfm';status=read(root/'status.json')
    if status['phase']!='candidate-done':return
    candidates=sorted(status['models'],key=lambda m:m['registeredImages'],reverse=True)
    if not candidates:put(root/'alignment.json',{'status':'no-reconstruction'});return
    m=candidates[0];p=poses(root/'exports'/m['model']/'images.txt')
    selection=read(r/'selection.json')['keyframes'];names={q['pts']:Path(q['path']).name for q in selection}
    old=read(r/'camera-track.json')['track']
    rows=[q for q in old if q['position'] is not None and names.get(q['pts']) in p]
    if len(rows)<6:put(root/'alignment.json',{'status':'insufficient-common-views','paired':len(rows)});return
    rows.sort(key=lambda q:q['t']);g=0;last=rows[0]['t'];groups=[]
    for r0 in rows:
        if r0['t']-last>5:g+=1
        groups.append(g);last=r0['t']
    x=np.array([p[names[q['pts']]][1] for q in rows]);rx=np.array([p[names[q['pts']]][0] for q in rows])
    y=np.array([q['evidence']['xyz'] for q in rows]);ry=np.array([q['evidence']['rotation'] for q in rows])
    sigma=np.array([q['evidence']['conditionalScatter90'] or np.median(pdist(y))*.025 for q in rows])
    result=validate(x,y,rx,ry,sigma,np.array(groups));result.update(model=m['model'],registeredImages=m['registeredImages'],points=m['points'],groups=len(set(groups)),mapModified=False)
    put(root/'alignment.json',result)
    print(json.dumps(result))
def test():
    rng=np.random.default_rng(24);x=rng.normal(size=(15,3));Q=Rotation.from_euler('xyz',[20,12,-44],degrees=True).as_matrix();s=2.5;t=np.array([1.5,-2.,4.])
    y=s*x@Q.T+t;rx=Rotation.random(15,random_state=rng).as_matrix();ry=rx@Q.T;g=np.repeat(np.arange(3),5)
    out=validate(x,y,rx,ry,np.ones(15)*.002,g); assert out['accepted'] and abs(out['scale']-s)<1e-6 and out['positionMedian']<1e-6 and out['rotationMedianDegrees']<1e-6
    y[g==2]+=np.array([4,0,2]);out2=validate(x,y,rx,ry,np.ones(15)*.002,g);assert not out2['accepted']
    print('synthetic correct similarity and misaligned held-out group checks passed')
if __name__=='__main__':
    if sys.argv[1]=='--test':test()
    else:run(Path(sys.argv[1]))
