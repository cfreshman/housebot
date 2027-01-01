"""One CPU-only normal-light depth-supported query/reference solve. Existing common PnP gate."""
import os,sys,time,json,hashlib,zipfile,io
os.environ["OMP_NUM_THREADS"]="1";os.environ["OPENBLAS_NUM_THREADS"]="1";os.environ["VECLIB_MAXIMUM_THREADS"]="1"
from pathlib import Path
from learned_pair import fit,validate,block_hold,LoFTR,torch,cv2,np
from normal_light_geometry import point_from_depth
def sha(b):return hashlib.sha256(b).hexdigest()
def frame(b):
 im=cv2.imdecode(np.frombuffer(b,np.uint8),cv2.IMREAD_COLOR);assert im is not None
 h,w=im.shape[:2];scale=min(640/w,640/h,1);ow=max(32,round(w*scale/8)*8);oh=max(32,round(h*scale/8)*8)
 a=cv2.cvtColor(cv2.resize(im,(ow,oh),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
 return torch.from_numpy(a.copy()).float()[None,None]/255,(w,h),(ow,oh)
def transfer(a,b,conf,geo,qsize,qmodel,rmodel):
 depth=geo["depth"];co=geo["confidence"];K=geo["K"];E=geo["E"];A=geo["newToOld"];dh,dw=depth.shape;qw,qh=qsize;qm_w,qm_h=qmodel;rm_w,rm_h=rmodel;rows=[];seen=set()
 for j in np.argsort(-conf):
  if conf[j]<.2:continue
  sx,sy=b[j];key=(int(sx//16),int(sy//16))
  if key in seen:continue
  u=float(sx)*dw/rm_w;v=float(sy)*dh/rm_h;ix,iy=int(round(u)),int(round(v))
  if not 2<=ix<dw-2 or not 2<=iy<dh-2:continue
  patch=depth[iy-2:iy+3,ix-2:ix+3];c=co[iy-2:iy+3,ix-2:ix+3]
  if not np.isfinite(patch).all() or np.any(patch<=0) or not np.isfinite(c).all():continue
  z=float(np.median(patch));spread=float((np.quantile(patch,.9)-np.quantile(patch,.1))/max(.001,z))
  if z<=0 or spread>.08:continue
  X=point_from_depth(u,v,z,K,E,A);y=a[j]*np.array([qw/qm_w,qh/qm_h]);seen.add(key)
  rows.append((X,y,block_hold(sx,sy)))
 return rows
def main():
 source=sys.argv[1];qpath=Path(sys.argv[2]);rpath=Path(sys.argv[3]);out=Path(sys.argv[4]);root=Path(__file__).parent;start=time.monotonic()
 with zipfile.ZipFile(qpath) as qz,zipfile.ZipFile(rpath) as rz:
  qm=json.loads(qz.read("manifest.json"));q=next(x for x in qm["queries"] if x["sourceId"]==source);qb=qz.read(q["file"]);assert sha(qb)==q["sha256"]
  m=json.loads(rz.read("manifest.json"));assert m["referenceBank"]=="normal-light" and m["mapFrameSha256"]==qm["scanFrameTransformSha256"] and m["depthValidation"]["eligibleForDenseTransfer"]
  rb=rz.read("reference.jpg");raw=rz.read("metric-depth.npz");assert sha(rb)==m["referenceSha256"] and sha(raw)==m["depthSha256"]
  geo=np.load(io.BytesIO(raw),allow_pickle=False);qt,qsize,qmodel=frame(qb);rt,rsize,rmodel=frame(rb);assert rsize==(2560,1440)
  model=LoFTR(pretrained=None).eval().cpu();ck=torch.load(root/"models/loftr_indoor.ckpt",map_location="cpu",weights_only=True);model.load_state_dict(ck["state_dict"],strict=True)
  with torch.inference_mode():o=model({"image0":qt,"image1":rt})
  a=o["keypoints0"].cpu().numpy();b=o["keypoints1"].cpu().numpy();c=o["confidence"].cpu().numpy()
  rows=transfer(a,b,c,geo,qsize,qmodel,rmodel);w,h=qsize;xx=np.array([r[0] for r in rows]);yy=np.array([r[1] for r in rows]);test=np.array([r[2] for r in rows],bool);tr=~test
  result={"sourceId":source,"frameSha256":q["sha256"],"observedAt":q["observedAt"],"captureClock":q["captureClock"],"referenceBank":"normal-light","referenceId":m["referenceId"],"mapFrameSha256":m["mapFrameSha256"],"alignmentSha256":m["alignmentSha256"],"scanView":m["scanView"],"referenceSha256":m["referenceSha256"],"depthSha256":m["depthSha256"],"depthValidation":m["depthValidation"],"denseMatches":len(a),"transferredDepthPoints":len(rows),"trainCount":int(tr.sum()),"heldoutCount":int(test.sum()),"device":"cpu","state":"insufficient-geometry","worldGeometryEligible":False}
  if len(rows)>=18 and tr.sum()>=12 and test.sum()>=6:
   candidate=fit(xx[tr],yy[tr],w,h)
   if candidate:
    _,v=candidate;train=validate(v,xx[tr],yy[tr],w,h);held=validate(v,xx[test],yy[test],w,h)
    ok=train["inliers"]>=18 and train["cells"]>=4 and held["inliers"]>=6 and held["cells"]>=3 and held["inliers"]/held["total"]>=.15 and train["median"]<6 and held["median"]<6 and held["p90"]<14
    result.update(train=train,heldout=held,hypothesis={"rvec":v[:3].tolist(),"tvec":v[3:6].tolist(),"focalPx":float(v[6]),"radialK1":float(v[7]),"width":w,"height":h,"independentGeometryVerified":bool(ok),"worldGeometryEligible":False},state="candidate-await-current-common-witness" if ok else "insufficient-geometry")
  result["seconds"]=time.monotonic()-start;out.write_text(json.dumps(result,allow_nan=False));out.chmod(0o600);print(json.dumps(result,allow_nan=False))
if __name__=="__main__":main()

