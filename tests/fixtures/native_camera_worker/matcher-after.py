def sha(b):return hashlib.sha256(b).hexdigest()

def read(z,m):
 b=z.read(m["file"]);assert sha(b)==m["sha256"] and len(b)==m["bytes"];return cv2.imdecode(np.frombuffer(b,np.uint8),cv2.IMREAD_COLOR)

def block_hold(ix,iy):
 return int.from_bytes(hashlib.blake2s(f"{int(ix)//40}:{int(iy)//40}".encode(),digest_size=2).digest(),"big")%4==0

def cells(p,w,h):return len(set((max(0,min(3,int(x/w*4))),max(0,min(3,int(y/h*4)))) for x,y in p))

def fit(train_x,train_y,w,h):
 if len(train_x)<12:return None
 best=None
 for f in np.array([.45,.60,.8,1.,1.25,1.55,1.9])*w:
  K=np.array([[f,0,w/2],[0,f,h/2],[0,0,1]],np.float64)
  ok,rv,tv,ix=cv2.solvePnPRansac(train_x,train_y,K,None,iterationsCount=1200,reprojectionError=5*w/1280,confidence=.999,flags=cv2.SOLVEPNP_EPNP)
  if not ok or ix is None or len(ix)<8:continue
  ix=ix.ravel()
  def err(v,xyz,uv):
   cc=np.array([[v[6],0,w/2],[0,v[6],h/2],[0,0,1]],np.float64);dd=np.array([v[7],0,0,0,0])
   return (cv2.projectPoints(xyz,v[:3],v[3:6],cc,dd)[0][:,0]-uv).reshape(-1)
  init=np.r_[rv.ravel(),tv.ravel(),f,0.]
  opt=least_squares(err,init,args=(train_x[ix],train_y[ix]),bounds=(np.r_[[-np.inf]*6,.35*w,-.25],np.r_[[np.inf]*6,2.2*w,.35]),loss="soft_l1",f_scale=3*w/1280,max_nfev=45)
  v=opt.x;rr=cv2.Rodrigues(v[:3])[0];positive=(train_x@rr.T+v[3:6])[:,2]>0
  errors=np.linalg.norm(err(v,train_x,train_y).reshape(-1,2),axis=1);inside=(errors<=6*w/1280)&positive
  score=(int(inside.sum()),cells(train_y[inside],w,h),-float(np.median(errors[inside])) if inside.any() else -1e9)
  if best is None or score>best[0]:best=(score,v)
 return best

def validate(v,x,y,w,h):
 K=np.array([[v[6],0,w/2],[0,v[6],h/2],[0,0,1]],np.float64);d=np.array([v[7],0,0,0,0]);r=cv2.Rodrigues(v[:3])[0]
 err=np.linalg.norm(cv2.projectPoints(x,v[:3],v[3:6],K,d)[0][:,0]-y,axis=1)*1280/w;ok=(err<=8)&((x@r.T+v[3:6])[:,2]>0)
 return dict(total=len(x),inliers=int(ok.sum()),cells=cells(y[ok],w,h),median=float(np.median(err[ok])) if ok.any() else None,p90=float(np.quantile(err[ok],.9)) if ok.any() else None)

def main():
 source=sys.argv[1];root=Path(__file__).parent;retrieval=Path(sys.argv[2]);depthbundle=Path(sys.argv[3]);weights=root/"models"/"loftr_indoor.ckpt";out=Path(sys.argv[4]);start=time.monotonic()
 with zipfile.ZipFile(retrieval) as z,zipfile.ZipFile(depthbundle) as dz:
  manifest=json.loads(z.read("manifest.json"));dm=json.loads(dz.read("manifest.json"))
  r=next(r for r in manifest["references"] if r["scanView"]==dm["scanView"])
  assert dm["parentRetrievalJobId"]==manifest["jobId"] and dm["referenceSha256"]==r["sha256"] and dm["mapFrameSha256"]==manifest["scanFrameTransformSha256"]
  raw=dz.read("metric-depth.npz");assert sha(raw)==dm["depthSha256"] and dm["depthValidation"]["eligibleForDenseTransfer"]
  geo=np.load(io.BytesIO(raw),allow_pickle=False);ref=read(z,r)
  if len(sys.argv)>5:
   with zipfile.ZipFile(sys.argv[5]) as qz:
    qm=json.loads(qz.read("manifest.json"));assert qm["scanFrameTransformSha256"]==dm["mapFrameSha256"]
    q=next(k for k in qm["queries"] if k["sourceId"]==source);query=read(qz,q)
  else:
   # Legacy query is only required when no exact fresh bundle was supplied.
   q=next(q for q in manifest["queries"] if q["sourceId"]==source);query=read(z,q)
  h,w=query.shape[:2]
  model=LoFTR(pretrained=None).eval().cpu();ck=torch.load(weights,map_location="cpu",weights_only=True);model.load_state_dict(ck["state_dict"],strict=True)
  assert next(model.parameters()).device.type=="cpu"
  with torch.inference_mode():o=model({"image0":tensor(query),"image1":tensor(ref)})
  a=o["keypoints0"].cpu().numpy();b=o["keypoints1"].cpu().numpy();c=o["confidence"].cpu().numpy()
  rows=dense_world(a,b,c,geo,w,h);xx=np.array([q[0] for q in rows]);yy=np.array([q[1] for q in rows]);test=np.array([q[2] for q in rows],bool);tr=~test
  result={"sourceId":source,"frameSha256":q["sha256"],"observedAt":q["observedAt"],"captureClock":q["captureClock"],"mapFrameSha256":dm["mapFrameSha256"],"scanView":dm["scanView"],"referenceSha256":r["sha256"],"depthSha256":dm["depthSha256"],"depthValidation":dm["depthValidation"],"denseMatches":len(a),"transferredDepthPoints":len(rows),"trainCount":int(tr.sum()),"heldoutCount":int(test.sum()),"device":"cpu","state":"insufficient-geometry","worldGeometryEligible":False}
  if len(rows)>=18 and tr.sum()>=12 and test.sum()>=6:
   candidate=fit(xx[tr],yy[tr],w,h)
   if candidate:
    _,v=candidate;train=validate(v,xx[tr],yy[tr],w,h);held=validate(v,xx[test],yy[test],w,h)
    ok=train["inliers"]>=18 and train["cells"]>=4 and held["inliers"]>=6 and held["cells"]>=3 and held["inliers"]/held["total"]>=.15 and held["median"]<=6 and held["p90"]<=14
    result.update(train=train,heldout=held,hypothesis={"rvec":v[:3].tolist(),"tvec":v[3:6].tolist(),"focalPx":float(v[6]),"radialK1":float(v[7]),"width":w,"height":h,"independentGeometryVerified":bool(ok),"worldGeometryEligible":False},state="candidate-await-render-and-independent-reference" if ok else "insufficient-geometry")
  result["seconds"]=time.monotonic()-start;out.write_text(json.dumps(result,allow_nan=False));out.chmod(0o600);print(json.dumps(result,allow_nan=False))
