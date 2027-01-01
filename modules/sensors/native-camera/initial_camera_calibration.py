"""Generic initial camera calibration diagnostic. No geometry writes; only candidate evidence.
Uses registered scan landmarks and fresh exact source frames; existing camera registration untouched.
"""
import os,sys,time,json,hashlib,sqlite3,math
os.environ["OMP_NUM_THREADS"]="1";os.environ["OPENBLAS_NUM_THREADS"]="1"
from pathlib import Path
import numpy as np,cv2
from scipy.optimize import least_squares
cv2.setNumThreads(1)
if os.name=="nt":
 import ctypes
 ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x4000)
ROOT=Path(__file__).resolve().parents[2];STATE=ROOT/"state"
sys.path.insert(0,str(ROOT/"research"/"question-loop-stage"))
from browser_sensor_registry import sources
from local_clip_broker import live_samples
from external_camera_ring import latest
def discover(state):
 for s in sources(state,"camera"):
  src=s["id"]
  # Registry enrollment alone not live; this accepts an actual fresh exact frame only.
  row=latest(src,age=4)
  if row is None:
   rows=live_samples(state,src,time.time()-4,time.time()+.25,"video-frame")
   row=rows[-1] if rows else None
  if row is not None and row[1].get("sha256")==hashlib.sha256(row[2]).hexdigest():yield s,row
def features(raw):
 im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_GRAYSCALE)
 if im is None:raise ValueError("image decode failed")
 h,w=im.shape;scale=min(1.5,1920/w)
 y=cv2.resize(im,(int(w*scale),int(h*scale)),interpolation=cv2.INTER_CUBIC) if scale!=1 else im
 kp,d=cv2.SIFT_create(nfeatures=3500,contrastThreshold=.018).detectAndCompute(y,None)
 return np.asarray([k.pt for k in kp],np.float64)/scale,d,w,h
def scan_views(state):
 base=state/"calibration";store=base/"gecko-scan/retry-cross";exp=store/"exports/0"
 a=np.load(base/"map-descriptors-v1.npz")
 x={int(i):p for i,p in zip(a["ids"],a["xyz"])}
 rows=[];ls=[l for l in (exp/"images.txt").read_text().splitlines() if not l.startswith("#")]
 for i in range(0,len(ls)-1,2):
  if not ls[i] or not ls[i+1]:continue
  iid=int(ls[i].split()[0]);pts=np.array(ls[i+1].split(),np.float64).reshape(-1,3)
  seen={int(p) for p in pts[:,2] if int(p) in x}
  if seen:rows.append((iid,pts,seen))
 return a,x,rows,store
def holdout(pid):
 return int.from_bytes(hashlib.blake2s(str(int(pid)).encode(),digest_size=2).digest(),"big")%4==0
def unique_match(query,desc,ids,ratio=.82):
 if len(desc)<2:return {}
 match=cv2.BFMatcher(cv2.NORM_L2)
 fwd=match.knnMatch(query,desc,k=min(5,len(desc)))
 out={}
 for row in fwd:
  m=row[0];pid=int(ids[m.trainIdx]);n=next((z for z in row[1:] if ids[z.trainIdx]!=pid),None)
  if n is None or m.distance>=ratio*n.distance:continue
  r=float(m.distance/n.distance)
  if pid not in out or r<out[pid][0]:out[pid]=(r,m.queryIdx,m.trainIdx)
 return out
def cells(p,w,h):
 return len(set((max(0,min(3,int(x/w*4))),max(0,min(3,int(y/h*4)))) for x,y in p))
def fit(train_x,train_y,w,h,focal_hypotheses=None):
 # All adaptive focal search and nonlinear refinement consume ONLY training points.
 if len(train_x)<12:return None
 best=None
 for f in (focal_hypotheses if focal_hypotheses else np.array([.45,.60,.8,1.,1.25,1.55,1.9])*w):
  K=np.array([[f,0,w/2],[0,f,h/2],[0,0,1]],np.float64)
  ok,rv,tv,ix=cv2.solvePnPRansac(train_x,train_y,K,None,iterationsCount=1200,reprojectionError=5*w/1280,confidence=.999,flags=cv2.SOLVEPNP_EPNP)
  if not ok or ix is None or len(ix)<8:continue
  ix=ix.ravel()
  def err(v,xyz,uv):
   cc=np.array([[v[6],0,w/2],[0,v[6],h/2],[0,0,1]],np.float64);dd=np.array([v[7],0,0,0,0])
   return (cv2.projectPoints(xyz,v[:3],v[3:6],cc,dd)[0][:,0]-uv).reshape(-1)
  init=np.r_[rv.ravel(),tv.ravel(),f,0.]
  fit=least_squares(err,init,args=(train_x[ix],train_y[ix]),bounds=(np.r_[[-np.inf]*6,.35*w,-.25],np.r_[[np.inf]*6,2.2*w,.35]),loss="soft_l1",f_scale=3*w/1280,max_nfev=45)
  v=fit.x;rr=cv2.Rodrigues(v[:3])[0];positive=(train_x@rr.T+v[3:6])[:,2]>0
  errors=np.linalg.norm(err(v,train_x,train_y).reshape(-1,2),axis=1);inside=(errors<=6*w/1280)&positive
  score=(int(inside.sum()),cells(train_y[inside],w,h),-float(np.median(errors[inside])) if inside.any() else -1e9)
  if best is None or score>best[0]:best=(score,v)
 return best
def validate(v,x,y,w,h):
 K=np.array([[v[6],0,w/2],[0,v[6],h/2],[0,0,1]],np.float64);d=np.array([v[7],0,0,0,0]);r=cv2.Rodrigues(v[:3])[0]
 err=np.linalg.norm(cv2.projectPoints(x,v[:3],v[3:6],K,d)[0][:,0]-y,axis=1)*1280/w
 ok=(err<=8)&((x@r.T+v[3:6])[:,2]>0)
 return dict(total=len(x),inliers=int(ok.sum()),cells=cells(y[ok],w,h),median=float(np.median(err[ok])) if ok.any() else None,p90=float(np.quantile(err[ok],.9)) if ok.any() else None)
def solve(record,row,state,view_ids=None,focal_hypotheses=None):
 at,m,raw=row; q,d,w,h=features(raw);a,x,views,store=scan_views(state)
 if d is None: return {"source":record["id"],"state":"no-features"}
 # Global descriptor retrieval uses only train landmark IDs for shortlist. Holdout never determines focal/pose.
 matcher=cv2.FlannBasedMatcher(dict(algorithm=1,trees=4),dict(checks=64))
 glob=matcher.knnMatch(d,a["descriptors"],k=5);votes=set()
 for rr in glob:
  v=rr[0];pid=int(a["ids"][v.trainIdx]);z=next((z for z in rr[1:] if a["ids"][z.trainIdx]!=pid),None)
  if z is not None and v.distance<.84*z.distance and not holdout(pid):votes.add(pid)
 top=([v for v in views if v[0] in view_ids] if view_ids else sorted(views,key=lambda v:len(v[2]&votes),reverse=True)[:6])
 db=sqlite3.connect("file:"+str(store/"database.db")+"?mode=ro",uri=True)
 best=None;details=[]
 for iid,pts,seen in top:
  r=db.execute("SELECT rows,cols,data FROM descriptors WHERE image_id=?",(iid,)).fetchone()
  if not r:continue
  desc=np.frombuffer(r[2],np.uint8).reshape(r[0],r[1]);ii=[j for j,p in enumerate(pts) if int(p[2]) in x and j<len(desc)]
  ids=pts[ii,2].astype(np.int64);md=desc[ii].astype(np.float32)
  ms=unique_match(d,md,ids,.82)
  # reject descriptor collisions by unique feature identity, retaining best match
  sorted_matches=sorted(ms.items(),key=lambda v:v[1][0]);uniq={}
  for pid,(_,j,k) in sorted_matches:
   if j not in uniq:uniq[j]=pid
  pids=list(uniq.values());qq=np.array([q[j] for j in uniq],np.float64);xx=np.array([x[p] for p in pids],np.float64)
  train=np.array([not holdout(p) for p in pids],bool);test=~train
  rec={"scanView":iid,"matches":len(pids),"train":int(train.sum()),"heldout":int(test.sum()),"retrievalVotes":len(seen&votes)}
  details.append(rec)
  if train.sum()<12 or test.sum()<6:continue
  f=fit(xx[train],qq[train],w,h,focal_hypotheses)
  if f is None:continue
  rec["fittedTrainInliers"]=f[0][0]
  if best is None or f[0]>best[0]:best=(f[0],f[1],xx[train],qq[train],xx[test],qq[test],iid)
 db.close()
 out={"source":record["id"],"frameSha256":m["sha256"],"observedAt":m["observedAt"],"width":w,"height":h,"keypoints":len(q),"trainingLandmarkVotes":len(votes),"viewDiagnostics":details,"state":"insufficient-geometry"}
 if best is not None:
  score,v,tx,ty,hx,hy,iid=best
  train=validate(v,tx,ty,w,h);hold=validate(v,hx,hy,w,h)
  out.update({"winningScanView":iid,"train":train,"heldout":hold,"focalPx":float(v[6]),"radialK1":float(v[7])})
  if train['inliers']>=18 and train['cells']>=4 and hold['inliers']>=6 and hold['cells']>=3 and hold['inliers']/hold['total']>=.15 and hold['median']<=6 and hold['p90']<=14:
   out['state']='candidate-requires-independent-frame-recheck';out['candidate']={"rvec":v[:3].tolist(),"tvec":v[3:6].tolist()}
 return out
if __name__=='__main__':
 requested=sys.argv[1] if len(sys.argv)>1 else None
 for record,row in discover(STATE):
  if requested and record["id"]!=requested:continue
  print(json.dumps(solve(record,row,STATE)),flush=True);break
 else:print(json.dumps({"state":"no-fresh-source"}))
