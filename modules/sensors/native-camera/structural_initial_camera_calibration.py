"""CPU-only source-independent structural retrieval/vanishing point diagnostic; no map changes."""
import os,sys,time,json,hashlib,math
os.environ["OMP_NUM_THREADS"]="1";os.environ["OPENBLAS_NUM_THREADS"]="1"
from pathlib import Path
import numpy as np,cv2
cv2.setNumThreads(1)
if os.name=="nt":
 import ctypes;ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x4000)
from initial_camera_calibration import STATE,discover,scan_views
def normalized(v):return v/max(1e-9,np.linalg.norm(v))
def appearance(img):
 # Local histogram, low-frequency contrast, broad edge orientation. No model/GPU.
 im=cv2.resize(img,(160,90),interpolation=cv2.INTER_AREA).astype(np.float32)
 gr=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)/255
 gr=(gr-gr.mean())/(gr.std()+.05)
 dx=cv2.Sobel(gr,cv2.CV_32F,1,0);dy=cv2.Sobel(gr,cv2.CV_32F,0,1)
 mag=np.hypot(dx,dy);ang=np.mod(np.arctan2(dy,dx),np.pi)
 parts=[]
 for y in range(3):
  for x in range(4):
   ys=slice(y*30,(y+1)*30);xs=slice(x*40,(x+1)*40)
   h=np.histogram(ang[ys,xs],bins=8,range=(0,np.pi),weights=mag[ys,xs])[0];parts.extend(normalized(h))
 dct=cv2.dct(gr)[:7,:9].reshape(-1)[1:]
 chrom=cv2.cvtColor(im/255,cv2.COLOR_BGR2HSV)
 c=np.histogram(chrom[:,:,0],bins=12,range=(0,360),weights=chrom[:,:,1])[0]
 return np.r_[normalized(parts)*.65,normalized(dct)*.25,normalized(c)*.1].astype(np.float32)
def unique_lines(img):
 im=cv2.resize(img,(640,360),interpolation=cv2.INTER_AREA);g=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
 ls=cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD).detect(g)[0]
 if ls is None:return np.empty((0,4))
 best={}
 for q in np.asarray(ls).reshape(-1,4):
  x1,y1,x2,y2=map(float,q);dx=x2-x1;dy=y2-y1;length=math.hypot(dx,dy)
  if length<27:continue
  theta=math.atan2(dy,dx)%math.pi;rho=math.cos(theta+math.pi/2)*(x1+x2)/2+math.sin(theta+math.pi/2)*(y1+y2)/2
  key=(round(theta/.05),round(rho/9))
  if key not in best or length>best[key][0]:best[key]=(length,q)
 return np.asarray([v[1] for v in sorted(best.values(),key=lambda v:-v[0])[:120]],np.float64)
def vp_score(lines,v):
 mid=(lines[:,:2]+lines[:,2:])/2;delta=lines[:,2:]-lines[:,:2];n=np.linalg.norm(delta,axis=1)
 k=v[:2]-mid*v[2];mag=np.linalg.norm(k,axis=1)
 cross=np.abs(delta[:,0]*k[:,1]-delta[:,1]*k[:,0])/np.maximum(1e-8,n*mag)
 return np.degrees(np.arcsin(np.clip(cross,0,1)))
def vp_diagnostic(img):
 ls=unique_lines(img)
 if len(ls)<12:return {"lineCount":len(ls),"state":"insufficient-structure"}
 # Split physical line clusters before fitting. Duplicate collinear detected fragments already merged.
 tr=np.arange(len(ls))%4!=0;train=ls[tr];test=ls[~tr]
 a=np.cross(np.c_[train[:,:2],np.ones(len(train))],np.c_[train[:,2:],np.ones(len(train))])
 vs=[];weights=np.minimum(np.linalg.norm(train[:,2:]-train[:,:2],axis=1),120)
 avail=np.ones(len(train),bool)
 for k in range(3):
  if avail.sum()<5:break
  idx=np.flatnonzero(avail)[:60];best=None
  for i in idx:
   for j in idx[idx>i]:
    v=np.cross(a[i],a[j]);v=v/max(1e-9,np.linalg.norm(v))
    if np.linalg.norm(v)<.5:continue
    e=vp_score(train,v);good=(e<3)&avail
    score=(float(weights[good].sum()),int(good.sum()))
    if best is None or score>best[0]:best=(score,v,good)
  if best is None or best[0][1]<5:break
  _,v,g=best;avail[g]=False;vs.append((v,g))
 if not vs:return {"lineCount":len(ls),"state":"no-consistent-vanishing-directions"}
 result=[];test_errors=np.array([vp_score(test,v) for v,g in vs]).T
 for i,(v,g) in enumerate(vs):
  # Assign holdout to closest fitted direction, avoiding repeated support.
  hit=(np.argmin(test_errors,axis=1)==i)&(test_errors[:,i]<3)
  result.append({"trainingSupport":int(g.sum()),"heldoutSupport":int(hit.sum()),"heldoutMedianAngleDeg":float(np.median(test_errors[hit,i])) if hit.any() else None,"finite":bool(abs(v[2])>1e-4)})
 # Focal from a pair of finite orthogonal vanishing directions, if feasible;
 # requires known physical orthogonality and heldout support. No translation is identifiable.
 foc=[]
 for i,(a,g) in enumerate(vs):
  for j,(b,h) in enumerate(vs):
   if j<=i or abs(a[2])<1e-4 or abs(b[2])<1e-4:continue
   af=a[:2]/a[2]-[320,180];bf=b[:2]/b[2]-[320,180];f2=-float(af@bf)
   if f2>0 and 100<math.sqrt(f2)<1200:foc.append({"pair":[i,j],"focalPxAt640":float(math.sqrt(f2)),"assumption":"orthogonal physical axes"})
 return {"lineCount":len(ls),"trainingLineCount":len(train),"heldoutLineCount":len(test),"families":result,"conditionalFocalCandidates":foc,"absoluteTranslationIdentifiable":False}
def run(record,row):
 m=row[1];im=cv2.imdecode(np.frombuffer(row[2],np.uint8),cv2.IMREAD_COLOR)
 src=appearance(im);base=STATE/"calibration"/"gecko-scan";ls=[l for l in (base/"retry-cross"/"exports"/"0"/"images.txt").read_text().splitlines() if not l.startswith("#")]
 scores=[];miss=0
 for i in range(0,len(ls)-1,2):
  if not ls[i]:continue
  f=ls[i].split();iid=int(f[0]);name=f[9];p=base/"frames"/name
  if not p.exists():miss+=1;continue
  q=cv2.imread(str(p),cv2.IMREAD_REDUCED_COLOR_4)
  if q is None:miss+=1;continue
  e=float(np.linalg.norm(appearance(q)-src));scores.append((e,iid,p))
 top=sorted(scores)[:5]
 out={"source":record["id"],"frameSha256":m["sha256"],"observedAt":m["observedAt"],"retrievalScannedViews":len(scores),"missing":miss,"closestScanViews":[{"scanView":i,"distance":e} for e,i,p in top],"sourceStructural":vp_diagnostic(im),"topScanStructural":[{"scanView":i,"diagnostic":vp_diagnostic(cv2.imread(str(p),cv2.IMREAD_REDUCED_COLOR_2))} for e,i,p in top[:2]],"state":"structural-hypotheses-only-not-pose"}
 return out
if __name__=="__main__":
 requested=sys.argv[1] if len(sys.argv)>1 else None
 for rec,row in discover(STATE):
  if requested and rec["id"]!=requested:continue
  print(json.dumps(run(rec,row)),flush=True);break
 else:print("no fresh source")


