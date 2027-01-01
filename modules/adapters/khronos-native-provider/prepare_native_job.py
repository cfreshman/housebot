#!/usr/bin/env python3
"""Bridge the existing Housebot native calibrated-depth job into Khronos native evidence.
Current-only COLMAP training partition, existing registered map frame, original scan PTS
and preceding session upper bound. Local geometry only; no RGB access, map changes or training.
"""
import argparse,csv,hashlib,json,pathlib,struct,sys,numpy as np
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def canonical(q):return json.dumps(q,sort_keys=True,separators=(",",":")).encode()
def read(p):return json.loads(p.read_text())
def rd(f,fmt):
 n=struct.calcsize("<"+fmt);b=f.read(n)
 if len(b)!=n:raise EOFError("truncated native COLMAP data")
 return struct.unpack("<"+fmt,b)
def points(path):
 with path.open("rb") as f:
  for _ in range(rd(f,"Q")[0]):
   i,x,y,z,r,g,b,e=rd(f,"QdddBBBd");n=rd(f,"Q")[0];track=np.frombuffer(f.read(n*8),dtype="<i4").reshape(n,2);yield i,(x,y,z),track[:,0]
  if f.read(1):raise ValueError("unexpected COLMAP model suffix")
def prepare_job(job,root,reader_path,out,stride=4):
 job=pathlib.Path(job).resolve();root=pathlib.Path(root).resolve();out=pathlib.Path(out).resolve();candidate=job.parents[1]
 sys.path.insert(0,str(pathlib.Path(reader_path).resolve()));from joint_alignment import images
 from scipy.spatial.transform import Rotation
 spec=read(job/"job.json");identity=spec["identity"];depth_receipt=job/"calibrated-depth/plane-sweep-receipt.json";dr=read(depth_receipt);status=read(job/"status.json")
 if status["calibratedDepthReceipt"]["sha256"]!=sha(depth_receipt) or dr["candidateFrameSha256"]!=identity["candidateFrameSha256"] or dr["sourceJobId"]!=spec["jobId"]:raise ValueError("existing calibrated depth receipt changed")
 source_model=candidate/spec["candidateModel"];hashes={n:sha(source_model/n) for n in identity["sparseSha256"]}
 if hashes!=identity["sparseSha256"] or hashes!=dr["sourceSparseSha256"] or hashlib.sha256(canonical(hashes)).hexdigest()!=identity["candidateFrameSha256"]:raise ValueError("candidate registered map frame mismatch")
 session=root/identity["captureSession"];sess=read(session/"session.json")
 if sha(session/"session.json")!=identity["captureSessionReceiptSha256"] or sess["phase"]!="saved" or sess["created"]!=identity["captureCreatedUnixMs"] or sess["finished"]!=identity["captureFinishedUnixMs"]:raise ValueError("current original session changed")
 capfile=session/"reconstruction/sfm/capture-manifest.json";cap=read(capfile);records={r["name"]:r for r in cap["frames"]}
 source={q["id"]:q for q in spec["imageEvidence"]};current={}
 for i,q in source.items():
  basename=q["name"].split("/")[-1];rec=records.get(basename)
  if rec is not None and rec["sha"]==q["sha256"]:current[i]=rec
 train={q["id"] for q in source.values() if q["role"]=="train"}
 if not train or not train.issubset(current):raise ValueError("native depth source includes outside current capture")
 earlier=[]
 for p in root.glob("*/session.json"):
  if p.parent==session:continue
  m=read(p);end=m.get("finished")
  if end and end<sess["created"]:earlier.append((int(end),p,sha(p)))
 if not earlier:raise ValueError("no verified preceding capture chronology bound")
 prior_upper,prior_path,prior_sha=max(earlier,key=lambda x:x[0])
 im=images(source_model);id_names={v[0]:n for n,v in im.items()}
 if set(source)!=set(id_names) or any(id_names[i]!=q["name"] for i,q in source.items()):raise ValueError("registered image identity mismatch")
 views=[]
 for row in dr["viewrows"]:
  i=int(row["image_id"]);q=source[i];rec=current[i];f=(depth_receipt.parent/row["file"]).resolve()
  if i not in train or q["name"]!=row["sourceImageName"] or q["sha256"]!=row["sourceSha256"] or not f.is_relative_to(depth_receipt.parent) or sha(f)!=row["sha256"]:raise ValueError("native depth source mismatch")
  ts=int(sess["created"])*1000000+round(float(rec["videoSeconds"])*1e9)
  if not sess["created"]*1000000<=ts<=sess["finished"]*1000000:raise ValueError("source PTS outside original session")
  views.append((ts,i,row,rec,f))
 if {i for _,i,*_ in views}!=train or len(views)!=len(train) or len({v[0] for v in views})!=len(views):raise ValueError("native current reference partition mismatch")
 if stride<1:raise ValueError("ray stride must be positive")
 views.sort();out.mkdir(parents=True,exist_ok=False);total=0;valid_total=0;receipt_views=[]
 with (out/"frames.tsv").open("w") as w:
  for ts,i,row,rec,f in views:
   with np.load(f,allow_pickle=False) as q:
    z=q["depth"];R=q["R"];t=q["t"];K=q["K"];valid=q["valid"]&(z>0)&np.isfinite(z);valid_total+=int(valid.sum())
    if int(valid.sum())!=row["valid_pixel_count"]:raise ValueError("native valid pixel count differs")
    y,x=np.mgrid[0:z.shape[0]:stride,0:z.shape[1]:stride];mask=valid[y,x];y,x=y[mask],x[mask]
    pix=np.c_[x,y,np.ones(len(x))];xyz=(pix@np.linalg.inv(K).T*z[y,x,None]-t)@R;origin=-t@R
    if not len(xyz) or not np.isfinite(xyz).all() or not np.allclose(R.T@R,np.eye(3),atol=1e-5) or np.linalg.det(R)<=0:raise ValueError("invalid native depth calibration")
    quat=Rotation.from_matrix(R.T).as_quat();fn=f"rays-{i}.f32le";xyz.astype("<f4").tofile(out/fn);total+=len(xyz)
    w.write(" ".join(map(str,[ts,fn,*origin,quat[3],*quat[:3],len(xyz)]))+"\n")
    receipt_views.append({"imageId":i,"sourceImageName":row["sourceImageName"],"sourceImageSha256":rec["sha"],"sourceVideoSeconds":rec["videoSeconds"],"sourcePts":rec["pts"],"derivedTimelineNs":ts,"depthArtifactSha256":row["sha256"],"geometryFile":fn,"geometrySha256":sha(out/fn),"validRays":len(xyz),"fullValidPixels":int(valid.sum())})
 counts={}
 with (out/"queries.tsv").open("w") as w:
  for pid,xyz,track in sorted(points(source_model/"points3D.bin")):
   # All source ids are in same exact registered joint model. Non-current evidence
   # is the historical partition, not an assertion of a specific timestamp.
   ids=set(map(int,track));prior=ids-set(current)
   if not ids.issubset(source):raise ValueError("unexpected historical track source")
   if not prior:continue
   g="prior-and-current" if ids&set(current) else "prior-only"
   counts[g]=counts.get(g,0)+1;w.write(" ".join(map(str,[pid,g,prior_upper*1000000,*xyz]))+"\n")
 if not counts:raise ValueError("no historical queries in joint model")
 receipt={"schema":1,"kind":"candidate-only-native-khronos-input","mapModified":False,"isAuthoritative":False,"scope":"Existing native COLMAP strictly current training-only source geometry; old versus current tracks in unchanged candidate map frame. No movement labels, raw RGB access or authoritative map change.","algorithm":"Khronos v1 published native RayVerificator + RayChangeDetector + RayBackgroundChangeDetector","khronosCommit":"63faadde6ed92220e78fb2f6ca86dcc54bb5cf9e","coordinateFrame":"joint COLMAP candidate, unscaled map units; native parameter profiles evaluated in known map units","candidateFrameSha256":identity["candidateFrameSha256"],"sparseSha256":hashes,"captureTime":None,"captureTimeReason":"Unverified exposure clock, derived relative original source PTS timeline only","captureSession":identity["captureSession"],"latestCaptureCreatedUnixMs":sess["created"],"latestCaptureFinishedUnixMs":sess["finished"],"priorCaptureUpperBoundUnixMs":prior_upper,"priorEpochSource":str(prior_path),"priorEpochReceiptSha256":prior_sha,"sourceDepthReceiptSha256":sha(depth_receipt),"sourceJobSha256":sha(job/"job.json"),"groupMapSha256":hashlib.sha256(canonical(sorted(current))).hexdigest(),"captureManifestSha256":sha(capfile),"sourceTimingVerified":cap.get("timingVerified"),"frames":len(views),"validRays":total,"fullValidPixels":valid_total,"rayRasterStride":stride,"priorQueryGroups":counts,"framesFileSha256":sha(out/"frames.tsv"),"queriesFileSha256":sha(out/"queries.tsv"),"views":receipt_views}
 (out/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n");return receipt
def main():
 p=argparse.ArgumentParser();p.add_argument("--job",type=pathlib.Path,required=True);p.add_argument("--root",type=pathlib.Path,required=True);p.add_argument("--reader-path",type=pathlib.Path,required=True);p.add_argument("--out",type=pathlib.Path,required=True);p.add_argument("--stride",type=int,default=4);a=p.parse_args();r=prepare_job(a.job,a.root,a.reader_path,a.out,a.stride);print(json.dumps({k:r[k] for k in ("frames","validRays","fullValidPixels","rayRasterStride","priorQueryGroups","candidateFrameSha256","mapModified")},indent=2))
if __name__=="__main__":main()
