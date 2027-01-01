def sha(b):return hashlib.sha256(b).hexdigest()

def read(z,m):
 b=z.read(m["file"]);assert sha(b)==m["sha256"] and len(b)==m["bytes"];return cv2.imdecode(np.frombuffer(b,np.uint8),cv2.IMREAD_COLOR)

def main():
 source=sys.argv[1];root=Path(__file__).parent;retrieval=Path(sys.argv[2]);depthbundle=Path(sys.argv[3]);weights=root/"models"/"loftr_indoor.ckpt";out=Path(sys.argv[4]);start=time.monotonic()
 with zipfile.ZipFile(retrieval) as z,zipfile.ZipFile(depthbundle) as dz:
  manifest=json.loads(z.read("manifest.json"));dm=json.loads(dz.read("manifest.json"))
  q=next(q for q in manifest["queries"] if q["sourceId"]==source);r=next(r for r in manifest["references"] if r["scanView"]==dm["scanView"])
  assert dm["parentRetrievalJobId"]==manifest["jobId"] and dm["referenceSha256"]==r["sha256"] and dm["mapFrameSha256"]==manifest["scanFrameTransformSha256"]
  raw=dz.read("metric-depth.npz");assert sha(raw)==dm["depthSha256"] and dm["depthValidation"]["eligibleForDenseTransfer"]
  geo=np.load(io.BytesIO(raw),allow_pickle=False);ref=read(z,r)
  if len(sys.argv)>5:
   with zipfile.ZipFile(sys.argv[5]) as qz:
    qm=json.loads(qz.read("manifest.json"));assert qm["scanFrameTransformSha256"]==dm["mapFrameSha256"]
    q=next(k for k in qm["queries"] if k["sourceId"]==source);query=read(qz,q)
  else:query=read(z,q)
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
