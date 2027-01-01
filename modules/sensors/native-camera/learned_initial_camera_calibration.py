"""Learned indoor LoFTR dense correspondence on actual source/scan views, CPU only. No map writes."""
import os,sys,time,json,hashlib
os.environ["OMP_NUM_THREADS"]="2";os.environ["OPENBLAS_NUM_THREADS"]="1";os.environ["TORCH_HOME"]="D:/HousebotModels/initial-localization";os.environ["CUDA_VISIBLE_DEVICES"]=""
from pathlib import Path
import numpy as np,cv2
from scipy.spatial import cKDTree
sys.path.insert(0,"D:/HousebotModels/initial-localization/deps")
import torch
torch.set_num_threads(2);torch.set_num_interop_threads(1)
from kornia.feature import LoFTR
from initial_camera_calibration import STATE,discover,scan_views,holdout,fit,validate
from structural_initial_camera_calibration import appearance
cv2.setNumThreads(1)
if os.name=="nt":
 import ctypes;ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x4000)
def image(raw):
 im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
 return im
def tensor(im):
 gray=cv2.cvtColor(cv2.resize(im,(640,360),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
 return torch.from_numpy(gray.copy()).float()[None,None]/255
def run(rec,row,max_pairs=3):
 m=row[1];query=image(row[2]);h,w=query.shape[:2];a,x,views,store=scan_views(STATE)
 model=LoFTR(pretrained=None).eval()
 ck=torch.load("D:/HousebotModels/initial-localization/loftr_indoor.ckpt",map_location="cpu",weights_only=True)
 model.load_state_dict(ck["state_dict"],strict=True)
 print(json.dumps({"phase":"loaded","device":str(next(model.parameters()).device),"source":rec["id"],"frameSha256":m["sha256"],"observedAt":m["observedAt"],"weightsBytes":Path("D:/HousebotModels/initial-localization/loftr_indoor.ckpt").stat().st_size}),flush=True)
 base=STATE/"calibration"/"gecko-scan";ls=[l for l in (store/"exports"/"0"/"images.txt").read_text().splitlines() if not l.startswith("#")]
 names={int(ls[i].split()[0]):ls[i].split()[9] for i in range(0,len(ls)-1,2) if ls[i]}
 vmap={i:(pts,seen) for i,pts,seen in views}
 descriptor=appearance(query);rank=[]
 for i,n in names.items():
  p=base/"frames"/n
  r=cv2.imread(str(p),cv2.IMREAD_REDUCED_COLOR_4)
  if r is not None:rank.append((float(np.linalg.norm(descriptor-appearance(r))),i))
 rank.sort();v0=tensor(query);best=None
 for distance,i in rank[:max_pairs]:
  ref=cv2.imread(str(base/"frames"/names[i]));rh,rw=ref.shape[:2];pts,seen=vmap[i];t=time.monotonic()
  with torch.inference_mode():out=model({"image0":v0,"image1":tensor(ref)})
  kp0=out["keypoints0"].cpu().numpy();kp1=out["keypoints1"].cpu().numpy();con=out["confidence"].cpu().numpy()
  # Only exact known 3D landmarks; a dense match is associated when extremely close
  # to the corresponding registered keypoint in its reference image.
  q=con>=.2;kp0,kp1,con=kp0[q],kp1[q],con[q]
  pids=[];uv=[];xyz=[];near_uncertainty=[];used=set()
  if len(kp1):
   tree=cKDTree(kp1)
   known=np.array([p for p in pts if int(p[2]) in x])
   scaled=known[:,:2]*np.array([640/rw,360/rh])
   ds,ix=tree.query(scaled,k=1)
   for j in np.argsort(ds):
    pid=int(known[j,2]);k=int(ix[j])
    if ds[j]>3.5 or pid in used or k in used:continue
    used.add(pid);used.add(k);pids.append(pid);xyz.append(x[pid]);uv.append(kp0[k]*np.array([w/640,h/360]));near_uncertainty.append(float(ds[j]))
  tr=np.array([not holdout(p) for p in pids],bool)
  rpt={"scanView":i,"appearanceDistance":distance,"denseMatches":len(kp0),"exactNearbyMapLandmarks":len(pids),"train":int(tr.sum()),"heldout":int((~tr).sum()),"seconds":time.monotonic()-t,"meanNearbyPx":float(np.mean(near_uncertainty)) if near_uncertainty else None}
  if len(pids)>=18 and tr.sum()>=12 and (~tr).sum()>=6:
   xx=np.array(xyz);yy=np.array(uv);candidate=fit(xx[tr],yy[tr],w,h)
   if candidate:
    rpt["trainingSupport"]=candidate[0][0]
    if best is None or candidate[0]>best[0]:best=(candidate[0],candidate[1],xx[tr],yy[tr],xx[~tr],yy[~tr],i)
  print(json.dumps(rpt),flush=True)
 if best:
  score,v,tx,ty,hx,hy,i=best
  train=validate(v,tx,ty,w,h);hold=validate(v,hx,hy,w,h)
  ok=train["inliers"]>=18 and train["cells"]>=4 and hold["inliers"]>=6 and hold["cells"]>=3 and hold["inliers"]/hold["total"]>=.15 and hold["median"]<=6 and hold["p90"]<=14
  print(json.dumps({"state":"candidate-await-independent-frame" if ok else "insufficient-geometry","scanView":i,"train":train,"heldout":hold,"focalPx":v[6],"noMapWrite":True}),flush=True)
 else:print(json.dumps({"state":"insufficient-geometry","noMapWrite":True}),flush=True)
if __name__=="__main__":
 req=sys.argv[1] if len(sys.argv)>1 else None
 for rec,row in discover(STATE):
  if req and rec["id"]!=req:continue
  run(rec,row);break
 else:print("no fresh source")
