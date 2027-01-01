"""Typed derived-room composition envelopes for the existing enrolled mTLS job.
No listener, credentials, generic execution or arbitrary file input here.
The existing single-job coordinator and worker own transport/authentication;
this module only validates and streams specifically declared native artifacts.
"""
import hashlib, json, os, pathlib, re, shutil, tempfile, zipfile
from collections import Counter

PHASE = "native-room-compose"
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
JOB = re.compile(r"[0-9a-f]{32}\Z")
IDENTITY_KEYS = ("sourceJobSha256", "sourceDepthReceiptSha256", "candidateFrameSha256",
                 "currentSurfaceReceiptSha256", "priorMapSha256", "nativeExecutableSha256",
                 "rayInputReceiptSha256", "frameTransformSha256", "historicalMeshSha256", "historicalTransformSha256")
BOUND_KEYS = ("historicalSourceKind", "priorUpperNs")
STATIC_INPUT = {
 "rays/receipt.json", "rays/frames.tsv",
 "historical/mesh.ply", "historical/status.json", "historical/normal-to-station-transform.json",
 "current/mesh.ply", "current/receipt.json", "current/job.json", "current/joint-to-station-transform.json",
}
OPTIONAL_INPUT = {"historical/source-composition-receipt.json"}
RESULT_FILES = {
 "product/receipt.json", "product/composed-native-candidate.ply",
 "product/historical-unobserved-retained.ply", "product/historical-vertex-native-states.tsv",
 "product/native.log", "historical-preparation/receipt.json",
}
OPTIONAL_RESULT = {"historical-preparation/original-to-qem-candidate-vertex.npy",
                   "historical-preparation/native-qem-collapses.npy"}

def digest_file(path):
 h=hashlib.sha256()
 with pathlib.Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024), b""):h.update(block)
 return h.hexdigest()

def require_digest(s):
 if not isinstance(s,str) or not DIGEST.fullmatch(s):raise ValueError("invalid digest")
 return s

def require_size(n):
 if type(n) is not int or n<=0:raise ValueError("invalid declared byte count")
 return n

def validate_identity(m):
 if m.get("phase")!=PHASE or not JOB.fullmatch(m.get("jobId","")) or m.get("profile")!="M36":
  raise ValueError("not an enrolled fixed room-composition job")
 for k in IDENTITY_KEYS:require_digest(m[k])
 if m.get("historicalSourceKind") not in ("accepted-current-map","measured-historical-seed"):raise ValueError("unknown historical source")
 require_size(m["priorUpperNs"])
 return m

def stream_copy(source, dest, count, expected_sha=None):
 """Use exact Content-Length and fail on EOF; caller already verifies enrollment.
 Transfer chunk size is an IO detail, never a limit on native observations."""
 remaining=require_size(count);h=hashlib.sha256()
 while remaining:
  b=source.read(min(1024*1024,remaining))
  if not b:raise EOFError("short native artifact")
  h.update(b);dest.write(b);remaining-=len(b)
 d=h.hexdigest()
 if expected_sha is not None and d!=require_digest(expected_sha):raise ValueError("native artifact digest mismatch")
 return d

def receive_atomic(stream,count,sha256,dest):
 """Materialize one already authorized job artifact in its owned local directory."""
 dest=pathlib.Path(dest);count=require_size(count);sha256=require_digest(sha256)
 if dest.exists():
  if dest.stat().st_size!=count or digest_file(dest)!=sha256:raise ValueError("immutable native artifact differs")
  # HTTP caller avoids re-uploading completed files; do not consume untrusted suffix.
  raise FileExistsError("identical native artifact already installed")
 if shutil.disk_usage(dest.parent).free<count:raise OSError("insufficient storage for declared native artifact")
 fd,temporary=tempfile.mkstemp(prefix=".native-room-transfer-",dir=dest.parent)
 temp=pathlib.Path(temporary)
 try:
  with os.fdopen(fd,"wb") as f:
   stream_copy(stream,f,count,sha256);f.flush();os.fsync(f.fileno())
  os.replace(temp,dest)
  return dest
 finally:
  if temp.exists():temp.unlink()

def safe_name(name):
 q=pathlib.PurePosixPath(name)
 if not name or q.is_absolute() or ".." in q.parts or "\\" in name or ":" in name or str(q)!=name:
  raise ValueError("unexpected artifact name")
 return name

def verify_member(z,item):
 n=safe_name(item["name"]);expected=require_digest(item["sha256"]);size=require_size(item["bytes"])
 if z.getinfo(n).file_size!=size:raise ValueError("native member size mismatch")
 with z.open(n) as f:
  h=hashlib.sha256()
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 if h.hexdigest()!=expected:raise ValueError("native member digest mismatch")
 return n

def inspect_archive(path,expected=None,result=False):
 """Verify exactly the declared geometry-only envelope before extraction/use."""
 with zipfile.ZipFile(path) as z:
  names=z.namelist()
  if len(names)!=len(set(names)):raise ValueError("duplicate archive members")
  m=validate_identity(json.loads(z.read("manifest.json")))
  members=m["files"];declared={safe_name(a["name"]) for a in members}
  if len(declared)!=len(members) or set(names)!=(declared|{"manifest.json"}):raise ValueError("native envelope membership mismatch")
  for a in members:verify_member(z,a)
  if expected:
   for k in ("jobId","phase","profile",*IDENTITY_KEYS,*BOUND_KEYS):
    if m[k]!=expected[k]:raise ValueError("native job identity mismatch")
  if result:
   require_digest(m["bundleSha256"]);require_digest(m["nativeExecutableSha256"])
   if not RESULT_FILES<=declared or not declared<=RESULT_FILES|OPTIONAL_RESULT:
    raise ValueError("unexpected native result membership")
   r=json.loads(z.read("product/receipt.json"));i=r["input"]
   if r["kind"]!="native-khronos-current-historical-composition-candidate" or r["isAuthoritative"] or r["mapModified"]:raise ValueError("native result is not candidate evidence")
   if r["identity"]["profile"]!="M36" or r["identity"]["candidateFrameSha256"]!=m["candidateFrameSha256"] or r["identity"]["nativeMeshExecutableSha256"]!=m["nativeExecutableSha256"] or i["currentNativeDepthSha256"]!=m["sourceDepthReceiptSha256"] or i["currentNativeSurfaceReceiptSha256"]!=m["currentSurfaceReceiptSha256"] or i["oldStatusSha256"]!=m["priorMapSha256"] or i["currentRayInputReceiptSha256"]!=m["rayInputReceiptSha256"] or i["jointToStationSha256"]!=m["frameTransformSha256"] or i["oldMeshSha256"]!=m["historicalMeshSha256"] or i["oldNormalToStationSha256"]!=m["historicalTransformSha256"] or i["oldPriorObservationUpperBoundNs"]!=m["priorUpperNs"]:raise ValueError("native result provenance mismatch")
   by={a["name"]:a for a in members}
   if by["historical-preparation/receipt.json"]["sha256"]!=r["identity"]["meshInputSha256"]:raise ValueError("native prep receipt mismatch")
   for a in r["artifacts"]:
    b=by["product/"+a["name"]]
    if b["sha256"]!=a["sha256"] or b["bytes"]!=a["bytes"]:raise ValueError("native artifact receipt mismatch")
  else:
   ray=json.loads(z.read("rays/receipt.json"))
   rayfiles={"rays/"+safe_name(v["geometryFile"]) for v in ray["views"]}
   if not STATIC_INPUT|rayfiles<=declared or not declared<=STATIC_INPUT|rayfiles|OPTIONAL_INPUT:raise ValueError("unexpected native input membership")
   by={a["name"]:a for a in members}
   for name,key in (("current/job.json","sourceJobSha256"),("current/receipt.json","currentSurfaceReceiptSha256"),("historical/status.json","priorMapSha256"),("rays/receipt.json","rayInputReceiptSha256"),("current/joint-to-station-transform.json","frameTransformSha256")):
    if by[name]["sha256"]!=m[key]:raise ValueError("native source receipt mismatch")
   if ray["sourceDepthReceiptSha256"]!=m["sourceDepthReceiptSha256"] or ray["sourceJobSha256"]!=m["sourceJobSha256"] or ray["candidateFrameSha256"]!=m["candidateFrameSha256"] or by["rays/frames.tsv"]["sha256"]!=ray["framesFileSha256"]:raise ValueError("native ray frame mismatch")
   previous=json.loads(z.read("historical/status.json"));surface=json.loads(z.read("current/receipt.json"))
   if by["historical/mesh.ply"]["sha256"]!=m["historicalMeshSha256"] or by["historical/normal-to-station-transform.json"]["sha256"]!=m["historicalTransformSha256"]:raise ValueError("historical artifact identity mismatch")
   if m["historicalSourceKind"]=="accepted-current-map":
    old=next(a for a in previous["canonicalAssets"] if a["name"]=="composed-native-candidate.ply")
    if not previous["isAuthoritative"] or previous["captureFinishedUnixMs"]*1000000!=m["priorUpperNs"] or old["sha256"]!=m["historicalMeshSha256"] or previous["frameTransform"]["sha256"]!=m["historicalTransformSha256"] or previous["sourceCompositionReceipt"]["sha256"]!=by["historical/source-composition-receipt.json"]["sha256"]:raise ValueError("prior accepted native provenance mismatch")
   else:
    if previous.get("state")!="completed" or previous.get("canonicalChanged") or previous.get("coordinateFrame")!="normal scan original COLMAP world" or "historical/source-composition-receipt.json" in declared:raise ValueError("historical seed is not existing measured surface")
   if ray.get("latestCaptureCreatedUnixMs") and m["priorUpperNs"]>=ray["latestCaptureCreatedUnixMs"]*1000000:raise ValueError("historical time does not predate current scan")
   raw=next(a for a in surface["artifacts"] if a["name"]=="mesh.ply")
   if raw["sha256"]!=by["current/mesh.ply"]["sha256"] or surface["evidence"]["candidateFrameSha256"]!=m["candidateFrameSha256"] or surface["evidence"]["depthReceiptSha256"]!=m["sourceDepthReceiptSha256"]:raise ValueError("current surface receipt mismatch")
   for v in ray["views"]:
    a=by["rays/"+v["geometryFile"]]
    if a["sha256"]!=v["geometrySha256"] or a["bytes"]!=v["validRays"]*12:raise ValueError("native ray file mismatch")
  return m

def extract_verified(path,dest,expected=None,result=False):
 m=inspect_archive(path,expected,result);dest=pathlib.Path(dest)
 if dest.exists():raise FileExistsError("native artifact extraction is immutable")
 if shutil.disk_usage(dest.parent).free<sum(a["bytes"] for a in m["files"]):raise OSError("insufficient native extraction storage")
 with tempfile.TemporaryDirectory(prefix=".native-room-extract-",dir=dest.parent) as td:
  pending=pathlib.Path(td)/"artifact";pending.mkdir()
  with zipfile.ZipFile(path) as z:
   for a in m["files"]:
    f=pending/a["name"];f.parent.mkdir(parents=True,exist_ok=True)
    with z.open(a["name"]) as src,f.open("xb") as out:stream_copy(src,out,a["bytes"],a["sha256"])
   (pending/"manifest.json").write_text(json.dumps(m,sort_keys=True)+"\n")
  pending.rename(dest)
 return dest

