"""Trusted local scan-watcher packaging/import for the existing enrolled mTLS
native-room-compose job type. No network service, new auth or map publication.
Callers own the already existing mapping lease and current accepted pointer.
"""
import hashlib,json,pathlib,zipfile,tempfile,shutil
from native_room_compose_transport import (
 PHASE, digest_file, inspect_archive, extract_verified, require_digest
)
P=pathlib.Path
def read(p):return json.loads(P(p).read_bytes())
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()

def package_completed_scan(*,job,surface_receipt,prepared_rays,frame_transform,prior_manifest,output_dir,native_executable_sha256):
 job=P(job).resolve();surface=P(surface_receipt).resolve();rays=P(prepared_rays).resolve();frame=P(frame_transform).resolve()
 prior=P(prior_manifest).resolve();out=P(output_dir).resolve();out.mkdir(parents=True,exist_ok=True)
 j=read(job);i=j["identity"];s=read(surface);r=read(rays/"receipt.json");previous=read(prior)
 if not previous["isAuthoritative"] or previous["captureFinishedUnixMs"]>=i["captureCreatedUnixMs"]:raise ValueError("prior map is not earlier accepted evidence")
 if r["sourceJobSha256"]!=digest_file(job) or r["candidateFrameSha256"]!=i["candidateFrameSha256"] or s["evidence"]["depthReceiptSha256"]!=r["sourceDepthReceiptSha256"]:raise ValueError("current native scan receipts differ")
 old_mesh=next(a for a in previous["canonicalAssets"] if a["name"]=="composed-native-candidate.ply")
 old_source=previous["sourceCompositionReceipt"];old_frame=previous["frameTransform"]
 files={"rays/receipt.json":rays/"receipt.json","rays/frames.tsv":rays/"frames.tsv",
  "historical/mesh.ply":P(old_mesh["path"]),"historical/status.json":prior,
  "historical/normal-to-station-transform.json":P(old_frame["path"]),
  "historical/source-composition-receipt.json":P(old_source["path"]),
  "current/mesh.ply":surface.parent/"mesh.ply","current/receipt.json":surface,
  "current/job.json":job,"current/joint-to-station-transform.json":frame}
 for v in r["views"]:
  p=(rays/v["geometryFile"]).resolve()
  if not p.is_relative_to(rays):raise ValueError("native ray leaves prepared input")
  files["rays/"+v["geometryFile"]]=p
 manifest={"phase":PHASE,"profile":"M36","sourceJobSha256":digest_file(job),
  "sourceDepthReceiptSha256":r["sourceDepthReceiptSha256"],"candidateFrameSha256":i["candidateFrameSha256"],
  "currentSurfaceReceiptSha256":digest_file(surface),"priorMapSha256":digest_file(prior),
  "nativeExecutableSha256":require_digest(native_executable_sha256),
  "rayInputReceiptSha256":digest_file(rays/"receipt.json"),"frameTransformSha256":digest_file(frame),"historicalMeshSha256":old_mesh["sha256"],"historicalTransformSha256":old_frame["sha256"],"historicalSourceKind":"accepted-current-map","priorUpperNs":previous["captureFinishedUnixMs"]*1000000}
 return _write_bundle(files,manifest,out)

def _write_bundle(files,manifest,out):
 manifest["files"]=[{"name":name,"bytes":p.stat().st_size,"sha256":digest_file(p)} for name,p in files.items()]
 # Stable content identity for interrupted transfers/reoffers. Camera jobs keep
 # their incumbent random job IDs. Existing mTLS route expects 32 hex characters.
 manifest["jobId"]=hashlib.sha256(canonical(manifest)).hexdigest()[:32]
 bundle=out/(manifest["jobId"]+".zip")
 if bundle.exists():
  found=inspect_archive(bundle)
  if found!=manifest:raise ValueError("existing native offload job differs")
  return bundle
 with tempfile.TemporaryDirectory(prefix=".native-compose-request-",dir=out) as td:
  path=P(td)/"request.zip"
  with zipfile.ZipFile(path,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
   for n,p in files.items():z.write(p,n)
   z.writestr("manifest.json",canonical(manifest))
  inspect_archive(path);path.rename(bundle)
 return bundle

def package_historical_seed_replay(*,job,surface_receipt,prepared_rays,frame_transform,old_mesh,old_status,old_transform,prior_upper_ns,output_dir,native_executable_sha256):
 """Explicit operator replay of the real first measured historical seed.
 No previous accepted-map fiction and no live authority update.
 """
 job=P(job).resolve();surface=P(surface_receipt).resolve();rays=P(prepared_rays).resolve();frame=P(frame_transform).resolve()
 old_mesh=P(old_mesh).resolve();old_status=P(old_status).resolve();old_transform=P(old_transform).resolve();out=P(output_dir).resolve();out.mkdir(parents=True,exist_ok=True)
 j=read(job);i=j["identity"];s=read(surface);r=read(rays/"receipt.json");old=read(old_status)
 if old.get("state")!="completed" or old.get("canonicalChanged") or old.get("coordinateFrame")!="normal scan original COLMAP world" or prior_upper_ns>=i["captureCreatedUnixMs"]*1000000:raise ValueError("not earlier original measured historical evidence")
 if r["sourceJobSha256"]!=digest_file(job) or r["candidateFrameSha256"]!=i["candidateFrameSha256"] or s["evidence"]["depthReceiptSha256"]!=r["sourceDepthReceiptSha256"]:raise ValueError("current native scan receipts differ")
 files={"rays/receipt.json":rays/"receipt.json","rays/frames.tsv":rays/"frames.tsv",
  "historical/mesh.ply":old_mesh,"historical/status.json":old_status,"historical/normal-to-station-transform.json":old_transform,
  "current/mesh.ply":surface.parent/"mesh.ply","current/receipt.json":surface,
  "current/job.json":job,"current/joint-to-station-transform.json":frame}
 for v in r["views"]:
  q=(rays/v["geometryFile"]).resolve()
  if not q.is_relative_to(rays):raise ValueError("native ray leaves prepared input")
  files["rays/"+v["geometryFile"]]=q
 manifest={"phase":PHASE,"profile":"M36","sourceJobSha256":digest_file(job),
  "sourceDepthReceiptSha256":r["sourceDepthReceiptSha256"],"candidateFrameSha256":i["candidateFrameSha256"],
  "currentSurfaceReceiptSha256":digest_file(surface),"priorMapSha256":digest_file(old_status),
  "nativeExecutableSha256":require_digest(native_executable_sha256),
  "rayInputReceiptSha256":digest_file(rays/"receipt.json"),"frameTransformSha256":digest_file(frame),
  "historicalMeshSha256":digest_file(old_mesh),"historicalTransformSha256":digest_file(old_transform),
  "historicalSourceKind":"measured-historical-seed","priorUpperNs":prior_upper_ns}
 return _write_bundle(files,manifest,out)

def import_native_candidate(bundle,result,job):
 """Install verified immutable candidate beside existing native mapping products."""
 bundle=P(bundle);result=P(result);job=P(job).resolve();m=inspect_archive(bundle);r=inspect_archive(result,m,result=True)
 if r["bundleSha256"]!=digest_file(bundle) or m["sourceJobSha256"]!=digest_file(job/"job.json"):raise ValueError("returned native composition is for another completed scan")
 base=job.parents[1];productroot=base/"temporal-mesh-composition-candidates";provenanceroot=base/"temporal-mesh-composition-provenance"
 productroot.mkdir(parents=True,exist_ok=True);provenanceroot.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix=".native-compose-return-",dir=base) as td:
  extract=extract_verified(result,P(td)/"verified",m,result=True);rec=read(extract/"product/receipt.json");key=rec["candidateKey"]
  if len(key)!=64 or require_digest(key)!=key:raise ValueError("invalid native composition key")
  product=productroot/key;provenance=provenanceroot/key
  if product.exists():
   if digest_file(product/"receipt.json")!=digest_file(extract/"product/receipt.json") or any(digest_file(product/a["name"])!=a["sha256"] for a in rec["artifacts"]):raise ValueError("immutable native candidate differs")
   return product/"receipt.json"
  if provenance.exists():raise ValueError("return provenance already staged")
  provenance.mkdir();shutil.copyfile(extract/"manifest.json",provenance/"offload-result-manifest.json")
  (extract/"historical-preparation").rename(provenance/"historical-preparation")
  (extract/"product").rename(product)
  return product/"receipt.json"



def atomic_json(path,record):
 path=P(path);path.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix=".native-compose-queue-",dir=path.parent) as td:
  temp=P(td)/"status.json";temp.write_bytes(canonical(record)+b"\n");temp.replace(path)

def enqueue_completed_scan(*,job,surface_receipt,prepared_rays,frame_transform,prior_manifest,native_executable_sha256):
 """One durable pending reference in the existing completed scan directory."""
 import time
 job=P(job).resolve();root=job.parent;out=root/"native-room-compose-offload"
 bundle=package_completed_scan(job=job,surface_receipt=surface_receipt,prepared_rays=prepared_rays,frame_transform=frame_transform,prior_manifest=prior_manifest,output_dir=out,native_executable_sha256=native_executable_sha256)
 return enqueue_bundle(root,bundle)

def enqueue_bundle(job_dir,bundle):
 """Only trusted local explicitly prepared exact typed bundle; no remote path."""
 import time
 root=P(job_dir).resolve();bundle=P(bundle).resolve()
 if not bundle.is_relative_to((root/"native-room-compose-offload").resolve()):raise ValueError("native offload bundle outside its own scan")
 m=inspect_archive(bundle);path=root/"native-room-compose-offload.json"
 previous=read(path) if path.is_file() else {}
 if previous.get("jobId")==m["jobId"]:
  if previous["bundleSha256"]!=digest_file(bundle):raise ValueError("queued native job changed")
  return previous
 record={"phase":PHASE,"state":"queued","jobId":m["jobId"],"sourceJobSha256":m["sourceJobSha256"],
         "bundleName":bundle.name,"bundleSha256":digest_file(bundle),"bundleBytes":bundle.stat().st_size,"created":time.time(),"priorMapSha256":m["priorMapSha256"],"currentSurfaceReceiptSha256":m["currentSurfaceReceiptSha256"],"nativeExecutableSha256":m["nativeExecutableSha256"],"frameTransformSha256":m["frameTransformSha256"],"rayInputReceiptSha256":m["rayInputReceiptSha256"]}
 atomic_json(path,record);return record

def dispatch_pending(scan_root,serve,dry_run=False):
 """Existing scheduled offload coordinator calls this when no camera job is ready.
 Same enrolled mTLS listener, stable durable job ID on timeout; no new scheduler.
 """
 import time
 root=P(scan_root).resolve();pending=[]
 for p in root.glob("*/reconstruction/*/native-dense-candidates/*/native-room-compose-offload.json"):
  try:
   m=read(p)
   if m["phase"]==PHASE and m["state"] in ("queued","awaiting-enrolled-worker") and p.resolve().is_relative_to(root):
    pending.append((m["created"],p,m))
  except (OSError,ValueError,KeyError):continue
 if not pending:return None
 _,p,m=min(pending,key=lambda q:q[0]);job=p.parent
 if not (job/"job.json").is_file() or digest_file(job/"job.json")!=m["sourceJobSha256"]:raise ValueError("pending room job source differs")
 bundle=job/"native-room-compose-offload"/m["bundleName"]
 if not bundle.resolve().is_relative_to((job/"native-room-compose-offload").resolve()) or digest_file(bundle)!=m["bundleSha256"] or bundle.stat().st_size!=m["bundleBytes"]:raise ValueError("pending room bundle changed")
 offer=inspect_archive(bundle)
 if offer["jobId"]!=m["jobId"]:raise ValueError("pending room job identity mismatch")
 if dry_run:return {"state":"would-dispatch-native-room-compose","jobId":offer["jobId"]}
 packet=serve(bundle)
 if not packet:
  m.update(state="awaiting-enrolled-worker",lastAttempt=time.time());atomic_json(p,m)
  return {"state":m["state"],"jobId":m["jobId"]}
 result=packet["result"]
 if result["state"]!="native-room-compose-candidate-ready":raise ValueError("unexpected typed native result")
 artifact=P(result["archive"])
 if not artifact.resolve().is_relative_to(bundle.parent.resolve()) or digest_file(artifact)!=result["archiveSha256"] or artifact.stat().st_size!=result["archiveBytes"]:raise ValueError("native returned archive changed")
 receipt=import_native_candidate(bundle,artifact,job)
 m.update(state="native-composition-candidate-ready",lastAttempt=time.time(),receipt=str(receipt),receiptSha256=digest_file(receipt));atomic_json(p,m)
 return {"state":m["state"],"jobId":m["jobId"],"receipt":str(receipt),"sha256":m["receiptSha256"]}

