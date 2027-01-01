"""Generated pure 2x-resize native geometry check; no private images or learned inference."""
import ast,hashlib,json
from pathlib import Path
import numpy as np,cv2
from scipy.optimize import least_squares
p=Path(__file__).parent/'fixtures/native_camera_worker/matcher-after.py';t=ast.parse(p.read_text());chosen=[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name in ('block_hold','cells','fit','validate')];ns=dict(np=np,cv2=cv2,hashlib=hashlib,least_squares=least_squares);exec(compile(ast.Module(body=chosen,type_ignores=[]),'exact native heldout geometry','exec'),ns)
cv2.setNumThreads(1);cv2.setRNGSeed(42);r=np.random.default_rng(42);n=140;w,h=720,1280;f=900.;K=np.array([[f,0,w/2],[0,f,h/2],[0,0,1]],float);D=np.array([.025,0,0,0,0.],float);rot=np.array([.08,-.07,.02]);tx=np.array([.12,-.19,.3]);X=r.uniform([-1.8,-2.8,3.5],[1.8,2.8,8.5],size=(n,3));uv=cv2.projectPoints(X,rot,tx,K,D)[0][:,0];ok=(uv[:,0]>5)&(uv[:,0]<w-5)&(uv[:,1]>5)&(uv[:,1]<h-5);X=X[ok];uv=uv[ok];held=np.array([ns['block_hold'](a[0],a[1]) for a in uv],bool);tr=~held;assert tr.sum()>=18 and held.sum()>=6
Khalf=K.copy();Khalf[:2]*=.5; uhalf=uv*.5; rays=cv2.undistortPoints(uv.reshape(-1,1,2),K,D);rayshalf=cv2.undistortPoints(uhalf.reshape(-1,1,2),Khalf,D);assert np.max(np.abs(rays-rayshalf))<1e-12
out=[]
for u,ww,hh in [(uv,w,h),(uhalf,w//2,h//2)]:
 cv2.setRNGSeed(42);fit=ns['fit'](X[tr],u[tr],ww,hh);assert fit is not None;_,v=fit;t=ns['validate'](v,X[tr],u[tr],ww,hh);q=ns['validate'](v,X[held],u[held],ww,hh);assert t['inliers']>=18 and t['cells']>=4 and q['inliers']>=6 and q['cells']>=3 and q['inliers']/q['total']>=.15 and q['median']<=6 and q['p90']<=14;out.append((v,t,q))
v1,t1,q1=out[0];v2,t2,q2=out[1];assert np.max(np.abs(v1[:6]-v2[:6]))<1e-5 and abs(v1[6]/2-v2[6])<1e-3 and abs(v1[7]-v2[7])<1e-5;print(json.dumps({'state':'generated-native-geometry-pass','train':int(tr.sum()),'heldout':int(held.sum()),'halfResizeRayMaxDiff':float(np.max(np.abs(rays-rayshalf))),'poseMaxDiff':float(np.max(np.abs(v1[:6]-v2[:6]))),'focalHalfErrorPx':float(abs(v1[6]/2-v2[6])),'fullHeldout':q1,'halfHeldout':q2,'scope':'synthetic pure resize only; crop/rotation/zoom/lens change not assumed'}))
