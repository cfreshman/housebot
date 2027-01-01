"""Validate existing dense scan depth against independent COLMAP sparse landmarks.
No capture or geometry writes; candidate depth unprojection is separately provenance-labeled.
"""
import os
os.environ["OMP_NUM_THREADS"]="1";os.environ["OPENBLAS_NUM_THREADS"]="1"
import sys,json,math
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.optimize import least_squares
from initial_camera_calibration import STATE,scan_views,holdout
def scan_depth(i,state=STATE):
 a,x,views,store=scan_views(state)
 base=state/"calibration"/"gecko-scan"
 ls=[l for l in (store/"exports"/"0"/"images.txt").read_text().splitlines() if not l.startswith("#")]
 line=next(ls[j].split() for j in range(0,len(ls)-1,2) if ls[j] and int(ls[j].split()[0])==i)
 _,qw,qx,qy,qz,tx,ty,tz,cid,name=line[:10]
 R=Rotation.from_quat(list(map(float,[qx,qy,qz,qw]))).as_matrix();t=np.array([tx,ty,tz],float)
 _,pts,seen=next(v for v in views if v[0]==i)
 depth_dir=base/"dream-depth-bright-504";target=None
 for meta in depth_dir.glob("batch-*.json"):
  j=json.loads(meta.read_text())
  if name in j.get("views",[]):
   batch=np.load(meta.with_suffix(".npz"));idx=list(batch["names"]).index(name);target=(batch,idx,meta.name);break
 if target is None:raise ValueError("no depth for registered scan image")
 batch,j,bname=target;depth=batch["depth"][j];conf=batch["confidence"][j];dh,dw=depth.shape
 # Capture raster from COLMAP camera intrinsics, independent of model depth resolution.
 lines=[s.split() for s in (store/"exports"/"0"/"cameras.txt").read_text().splitlines() if s and not s.startswith("#")]
 cam=next(s for s in lines if s[0]==cid);assert cam[1]=="SIMPLE_RADIAL"
 w,h=map(int,cam[2:4]);f,cx,cy,k=map(float,cam[4:])
 pids=[];actual=[];pred=[];weights=[]
 for u,v,p in pts:
  pid=int(p)
  if pid not in x:continue
  c=R@x[pid]+t
  if c[2]<=0:continue
  ix=int(round(u/w*(dw-1)));iy=int(round(v/h*(dh-1)))
  if not 0<=ix<dw or not 0<=iy<dh:continue
  d=float(depth[iy,ix]);co=float(conf[iy,ix])
  if not np.isfinite(d) or d<=0 or not np.isfinite(co):continue
  pids.append(pid);actual.append(c[2]);pred.append(d);weights.append(co)
 actual=np.array(actual);pred=np.array(pred);tr=np.array([not holdout(p) for p in pids],bool)
 if tr.sum()<20 or (~tr).sum()<8:raise ValueError("insufficient independent scan-depth calibration points")
 # choose direct scale vs affine using training error only, validate independent holdouts once.
 init=np.median(actual[tr]/pred[tr]);options=[]
 for mode in ("scale","affine"):
  def estimate(v,p):return v[0]*p+(v[1] if mode=="affine" else 0.)
  fit=least_squares(lambda v:(estimate(v,pred[tr])-actual[tr])/actual[tr],x0=[init,0] if mode=="affine" else [init],bounds=([0,-np.inf],[np.inf,np.inf]) if mode=="affine" else ([0],[np.inf]),loss="soft_l1",f_scale=.1,max_nfev=30)
  e=np.abs((estimate(fit.x,pred[tr])-actual[tr])/actual[tr]);options.append((float(np.median(e))+.01*(mode=="affine"),mode,fit.x))
 _,mode,v=min(options,key=lambda x:x[0]);a,b=float(v[0]),float(v[1]) if mode=="affine" else 0
 rel=np.abs((a*pred+b-actual)/actual)
 out={"scanView":i,"batch":bname,"depthMapSize":[dw,dh],"landmarkCount":len(actual),"trainCount":int(tr.sum()),"heldoutCount":int((~tr).sum()),"model":mode,"scale":a,"offset":b,
 "trainMedianRelativeDepthError":float(np.median(rel[tr])),"heldoutMedianRelativeDepthError":float(np.median(rel[~tr])),"heldoutP90RelativeDepthError":float(np.quantile(rel[~tr],.9)),"heldoutWithin10Percent":int((rel[~tr]<.1).sum()),
 "eligibleForDenseTransfer":bool(np.median(rel[~tr])<=.08 and np.quantile(rel[~tr],.9)<=.2)}
 return out,(depth,conf,R,t,w,h,f,cx,cy,k,a,b)
if __name__=="__main__":
 for i in map(int,sys.argv[1:]):
  try:out,_=scan_depth(i);print(json.dumps(out),flush=True)
  except (ValueError,StopIteration,KeyError,OSError) as e:print(json.dumps({"scanView":i,"state":"unavailable","reason":str(e)}),flush=True)
