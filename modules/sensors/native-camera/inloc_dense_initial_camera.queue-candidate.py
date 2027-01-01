"""InLoc-style dense image-to-metric-scan pose proposal. CPU-only, read-only diagnostic."""
import os,sys,time,json,hashlib
os.environ["OMP_NUM_THREADS"]="1";os.environ["OPENBLAS_NUM_THREADS"]="1";os.environ["TORCH_HOME"]="D:/HousebotModels/initial-localization";os.environ["CUDA_VISIBLE_DEVICES"]=""
from pathlib import Path
import numpy as np,cv2
from initial_camera_calibration import STATE,discover,fit,validate
from structural_initial_camera_calibration import appearance
from validate_dense_scan_depth import scan_depth
cv2.setNumThreads(1)
if os.name=="nt":
 import ctypes;ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x40)
def block_hold(ix,iy):
 # Split whole spatial groups, not nearby individual dense matches.
 return int.from_bytes(hashlib.blake2s(f"{ix//40}:{iy//40}".encode(),digest_size=2).digest(),"big")%4==0
def rank_depth_supported(query):
 base=STATE/"calibration"/"gecko-scan";ls=[l for l in (base/"retry-cross"/"exports"/"0"/"images.txt").read_text().splitlines() if not l.startswith("#")]
 names={int(ls[i].split()[0]):ls[i].split()[9] for i in range(0,len(ls)-1,2) if ls[i]}
 has=set()
 for p in (base/"dream-depth-bright-504").glob("batch-*.json"):
  has.update(json.loads(p.read_text()).get("views",[]))
 src=appearance(query);rank=[]
 for i,name in names.items():
  if name not in has:continue
  p=base/"frames"/name;q=cv2.imread(str(p),cv2.IMREAD_REDUCED_COLOR_4)
  if q is not None:rank.append((float(np.linalg.norm(appearance(q)-src)),i,p))
 return sorted(rank)
def get_model():
 sys.path.insert(0,"D:/HousebotModels/initial-localization/deps")
 import torch
 torch.set_num_threads(1);torch.set_num_interop_threads(1)
 from kornia.feature import LoFTR
 model=LoFTR(pretrained=None).eval();ck=torch.load("D:/HousebotModels/initial-localization/loftr_indoor.ckpt",map_location="cpu",weights_only=True)
 model.load_state_dict(ck["state_dict"],strict=True);return torch,model
def tensor(torch,img):
 gray=cv2.cvtColor(cv2.resize(img,(640,360),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
 return torch.from_numpy(gray.copy()).float()[None,None]/255
def dense_world(kp0,kp1,con,geo,w,h):
 depth,conf,R,t,rw,rh,f,cx,cy,k,scale,offset=geo
 K=np.array([[f,0,cx],[0,f,cy],[0,0,1]],np.float64);D=np.array([k,0,0,0,0],np.float64)
 dh,dw=depth.shape;out=[];seen=set()
 # A single match per 16x16 pixel region, prioritize stronger learned confidence.
 for j in np.argsort(-con):
  if con[j]<.2:continue
  sx,sy=kp1[j];key=(int(sx//16),int(sy//16))
  if key in seen:continue
  u,v=sx*rw/640,sy*rh/360
  ix,iy=int(round(u/rw*(dw-1))),int(round(v/rh*(dh-1)))
  if not 2<=ix<dw-2 or not 2<=iy<dh-2:continue
  patch=depth[iy-2:iy+3,ix-2:ix+3];co=conf[iy-2:iy+3,ix-2:ix+3]
  if not np.isfinite(patch).all() or np.any(patch<=0) or not np.isfinite(co).all():continue
  z=float(np.median(patch))*scale+offset
  # Reject depth discontinuity where neighboring pixels are not same surface.
  spread=float((np.quantile(patch,.9)-np.quantile(patch,.1))*scale/max(.001,z))
  if z<=0 or spread>.08:continue
  norm=cv2.undistortPoints(np.array([[[u,v]]],np.float64),K,D)[0,0]
  X=R.T@(np.r_[norm*z,z]-t)
  y=kp0[j]*np.array([w/640,h/360])
  seen.add(key);out.append((X,y,block_hold(sx,sy),float(con[j]),spread,key))
 return out
def run(rec,row,pair_cap=1,exclude_views=(),preferred_view=None):
 m=row[1];query=cv2.imdecode(np.frombuffer(row[2],np.uint8),cv2.IMREAD_COLOR);h,w=query.shape[:2]
 ranking=[v for v in rank_depth_supported(query) if v[1] not in exclude_views]
 if preferred_view is not None:ranking=sorted(ranking,key=lambda v:(v[1]!=preferred_view,v[0]))
 receipt={"source":rec["id"],"observedAt":m["observedAt"],"frameSha256":m["sha256"],"packetIdentity":m.get("packetIdentity"),"captureClock":m.get("captureClock"),"width":w,"height":h,"rankedDepthSupportedViews":[{"scanView":i,"distance":d} for d,i,p in ranking[:5]],"evaluations":[],"noMapWrite":True}
 print(json.dumps(receipt),flush=True)
 if not ranking:return {**receipt,"state":"no-remaining-depth-supported-view"}
 torch,model=get_model();q=tensor(torch,query);best=None
 for distance,i,path in ranking[:pair_cap]:
  t0=time.monotonic();depth_diag,geo=scan_depth(i)
  if not depth_diag["eligibleForDenseTransfer"]:
   out={"scanView":i,"depthValidation":depth_diag,"state":"depth-not-verified"};receipt["evaluations"].append(out);print(json.dumps(out),flush=True);continue
  img=cv2.imread(str(path))
  with torch.inference_mode(): o=model({"image0":q,"image1":tensor(torch,img)})
  a=o["keypoints0"].cpu().numpy();b=o["keypoints1"].cpu().numpy();c=o["confidence"].cpu().numpy()
  rows=dense_world(a,b,c,geo,w,h);xx=np.array([z[0] for z in rows]);yy=np.array([z[1] for z in rows]);test=np.array([z[2] for z in rows],bool);train=~test
  out={"scanView":i,"denseMatches":len(a),"transferredDepthPoints":len(rows),"train":int(train.sum()),"heldout":int(test.sum()),"depthValidation":depth_diag,"seconds":time.monotonic()-t0}
  if len(rows)>=18 and train.sum()>=12 and test.sum()>=6:
   f=fit(xx[train],yy[train],w,h)
   if f:
    out["trainFit"]=f[0][0]
    if best is None or f[0]>best[0]:best=(f[0],f[1],xx[train],yy[train],xx[test],yy[test],i)
  receipt["evaluations"].append(out);print(json.dumps(out),flush=True)
 if best:
  score,v,tx,ty,hx,hy,i=best;train=validate(v,tx,ty,w,h);test=validate(v,hx,hy,w,h)
  ok=train["inliers"]>=18 and train["cells"]>=4 and test["inliers"]>=6 and test["cells"]>=3 and test["inliers"]/test["total"]>=.15 and test["median"]<=6 and test["p90"]<=14
  result={"state":"candidate-await-render-and-independent-frame" if ok else "insufficient-geometry","scanView":i,"train":train,"heldout":test,"focalPx":float(v[6]),"radialK1":float(v[7]),"hypothesis":{"rvec":v[:3].tolist(),"tvec":v[3:6].tolist(),"focalPx":float(v[6]),"radialK1":float(v[7]),"width":w,"height":h,"independentGeometryVerified":bool(ok),"worldGeometryEligible":False},"noMapWrite":True}
  print(json.dumps(result),flush=True);return {**receipt,**result}
 else:
  result={"state":"insufficient-geometry","noMapWrite":True};print(json.dumps(result),flush=True);return {**receipt,**result}
if __name__=="__main__":
 req=sys.argv[1] if len(sys.argv)>1 else None
 for rec,row in discover(STATE):
  if req and rec["id"]!=req:continue
  run(rec,row);break
 else:print("no fresh source")
