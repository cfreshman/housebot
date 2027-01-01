"""Fixed native Hydra depth-only enrolled job. No RGB/semantic labels or authority.
Reuses the verified existing depth archive, native component and result importer.
"""
import hashlib,json,os,pathlib,re,shutil,subprocess,tempfile,time,zipfile,sys
from native_room_compose_transport import (JOB,require_digest,require_size,digest_file,verify_member,
 safe_name,stream_copy,receive_atomic)
P=pathlib.Path
PHASE="native-hydra"
KEYS=("sourceJobSha256","sourceDepthReceiptSha256","sourceTimingReceiptSha256","candidateFrameSha256",
      "sourceCaptureManifestSha256","sourceArchiveSha256","sourceManifestSha256",
      "nativeExecutableSha256","nativeSourceSha256","nativeBuildSha256")
INPUT_NAMES={"input/hydra-depth-only-input.zip","input/job.json"}
RESULT_NAMES={"output/hydra-result.zip"}
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def read(p):return json.loads(P(p).read_bytes())
def digest_bytes(b):return hashlib.sha256(b).hexdigest()

def validate_manifest(m,expected=None):
 if m.get("phase")!=PHASE or not JOB.fullmatch(m.get("jobId","")):raise ValueError("not fixed native Hydra job")
 for k in KEYS:require_digest(m[k])
 if not isinstance(m.get("captureSession"),str) or not m["captureSession"]:raise ValueError("missing capture identity")
 if expected:
  for k in ("phase","jobId","captureSession",*KEYS):
   if m[k]!=expected[k]:raise ValueError("native Hydra job identity differs")
 return m

def inspect_depth_archive(z,m):
 names=z.namelist()
 if len(names)!=len(set(names)):raise ValueError("duplicate depth members")
 raw=z.read("manifest.json");d=json.loads(raw);i=d["identity"]
 if digest_bytes(json.dumps(d).encode())!=m["sourceManifestSha256"]:raise ValueError("depth manifest changed")
 for k in ("sourceJobSha256","sourceDepthReceiptSha256","sourceTimingReceiptSha256","candidateFrameSha256","sourceCaptureManifestSha256","captureSession"):
  if i[k]!=m[k]:raise ValueError("calibrated depth identity mismatch")
 if digest_bytes(z.read("frames.tsv"))!=d["framesSha256"]:raise ValueError("calibrated depth timeline changed")
 rows=d["views"];files={safe_name(v["rasterFile"]) for v in rows}
 if len(files)!=len(rows) or set(names)!=(files|{"manifest.json","frames.tsv"}):raise ValueError("unexpected depth members")
 if len(rows)!=len({v["imageId"] for v in rows}):raise ValueError("duplicate calibrated image identity")
 for row in rows:
  n=row["rasterFile"]
  if not re.fullmatch(r"[0-9]+\.depth\.f32le",n):raise ValueError("not a native masked float depth raster")
  w=require_size(row["width"]);h=require_size(row["height"])
  if not 0<row["validPixels"]<=w*h:raise ValueError("invalid measured pixel count")
  verify_member(z,{"name":n,"sha256":row["rasterSha256"],"bytes":w*h*4})
 return d

def inspect_native_result(z,m):
 if set(z.namelist())!={"receipt.json","native-dsg.json","native-log.txt"} or len(z.namelist())!=3:raise ValueError("unexpected native Hydra output")
 r=json.loads(z.read("receipt.json"));i=r["identity"]
 if r["kind"]!="candidate-native-hydra-room-place-geometry" or r["isAuthoritative"] is not False or r["mapModified"] is not False or r["metric"] is not False or r["semanticLabels"] is not False:raise ValueError("native Hydra output scope changed")
 for field,key in (("sourceJobSha256","sourceJobSha256"),("sourceDepthReceiptSha256","sourceDepthReceiptSha256"),
  ("sourceTimingReceiptSha256","sourceTimingReceiptSha256"),("candidateFrameSha256","candidateFrameSha256"),
  ("sourceCaptureManifestSha256","sourceCaptureManifestSha256"),("sourceArchiveSha256","sourceArchiveSha256"),
  ("sourceManifestSha256","sourceManifestSha256"),("nativeExeSha256","nativeExecutableSha256"),
  ("nativeSourceSha256","nativeSourceSha256"),("nativeBuildSha256","nativeBuildSha256"),("captureSession","captureSession")):
  if i[field]!=m[key]:raise ValueError("native Hydra exact source/provider binding differs")
 if r["candidateFrameSha256"]!=m["candidateFrameSha256"] or r["captureSession"]!=m["captureSession"] or digest_bytes(canonical(i))!=r["candidateKey"]:raise ValueError("native Hydra candidate identity")
 artifacts={a["name"]:a for a in r["artifacts"]}
 if set(artifacts)!={"native-dsg.json","native-log.txt"}:raise ValueError("unexpected Hydra receipt artifacts")
 for n,a in artifacts.items():
  if digest_bytes(z.read(n))!=a["sha256"]:raise ValueError("native Hydra artifact changed")
 g=json.loads(z.read("native-dsg.json"));nodes={str(n["id"]):n for n in g["nodes"]}
 if len(nodes)!=len(g["nodes"]) or len(g["edges"])!=r["edges"] or sum(n["layer"]==3 for n in nodes.values())!=r["places"] or sum(n["layer"]==4 for n in nodes.values())!=r["rooms"] or any(str(e["source"]) not in nodes or str(e["target"]) not in nodes for e in g["edges"]):raise ValueError("native graph IDs/counts differ")
 return r

def inspect_archive(path,expected=None,result=False):
 with zipfile.ZipFile(path) as z:
  names=z.namelist();m=validate_manifest(json.loads(z.read("manifest.json")),expected)
  members=m["files"];by={safe_name(a["name"]):a for a in members};allowed=RESULT_NAMES if result else INPUT_NAMES
  if len(names)!=len(set(names)) or len(by)!=len(members) or set(by)!=allowed or set(names)!=allowed|{"manifest.json"}:raise ValueError("unexpected typed Hydra envelope")
  for a in members:verify_member(z,a)
  if result:
   require_digest(m["bundleSha256"])
   with z.open("output/hydra-result.zip") as f,zipfile.ZipFile(f) as inner:inspect_native_result(inner,m)
  else:
   if by["input/job.json"]["sha256"]!=m["sourceJobSha256"] or by["input/hydra-depth-only-input.zip"]["sha256"]!=m["sourceArchiveSha256"]:raise ValueError("Hydra source files differ")
   j=json.loads(z.read("input/job.json"))
   if j["identity"]["candidateFrameSha256"]!=m["candidateFrameSha256"] or j["identity"]["captureSession"]!=m["captureSession"]:raise ValueError("Hydra scan frame differs")
   with z.open("input/hydra-depth-only-input.zip") as f,zipfile.ZipFile(f) as inner:inspect_depth_archive(inner,m)
 return m

def _write_bundle(path,files,m):
 m=dict(m);m["files"]=[{"name":n,"sha256":digest_file(p),"bytes":p.stat().st_size} for n,p in files.items()]
 with zipfile.ZipFile(path,"x",compression=zipfile.ZIP_STORED) as z:
  for n,p in files.items():z.write(p,n)
  z.writestr("manifest.json",canonical(m))
 return m

def package_hydra(job,depth_archive,provider,output_dir):
 job=P(job).resolve();depth=P(depth_archive).resolve();out=P(output_dir).resolve();out.mkdir(parents=True,exist_ok=True)
 with zipfile.ZipFile(depth) as z:raw=z.read("manifest.json");d=json.loads(raw)
 i=d["identity"];j=read(job/"job.json")
 m={"phase":PHASE,"captureSession":i["captureSession"],"sourceArchiveSha256":digest_file(depth),"sourceManifestSha256":digest_bytes(json.dumps(d).encode())}
 for k in ("sourceJobSha256","sourceDepthReceiptSha256","sourceTimingReceiptSha256","candidateFrameSha256","sourceCaptureManifestSha256"):m[k]=i[k]
 for k in ("nativeExecutableSha256","nativeSourceSha256","nativeBuildSha256"):m[k]=require_digest(provider[k])
 if m["sourceJobSha256"]!=digest_file(job/"job.json") or m["sourceDepthReceiptSha256"]!=digest_file(job/"calibrated-depth/plane-sweep-receipt.json") or m["candidateFrameSha256"]!=j["identity"]["candidateFrameSha256"]:raise ValueError("Hydra source job differs")
 m["jobId"]=digest_bytes(canonical(m))[:32]
 bundle=out/(m["jobId"]+".zip");files={"input/hydra-depth-only-input.zip":depth,"input/job.json":job/"job.json"}
 if bundle.exists():inspect_archive(bundle,m);return bundle
 with tempfile.TemporaryDirectory(prefix=".native-hydra-",dir=out) as td:
  temp=P(td)/"request.zip";_write_bundle(temp,files,m);inspect_archive(temp);temp.rename(bundle)
 return bundle

def run_fixed_native(bundle,m,spool,provider):
 bundle=P(bundle);work=P(spool)/m["jobId"];work.mkdir(parents=True,exist_ok=True);result=work/"result.zip"
 if result.is_file():
  r=inspect_archive(result,m,True)
  if r["bundleSha256"]!=digest_file(bundle):raise ValueError("cached Hydra result input changed")
  return result
 exe=P(provider["nativeExecutable"]);src=P(provider["nativeSource"]);build=P(provider["nativeBuild"]);verify=P(provider["verifierScript"]);python=P(provider["python"])
 for p in (exe,src,build,verify,python):
  if not p.is_absolute() or not p.is_file():raise ValueError("local fixed Hydra provider unavailable")
 if any(digest_file(p)!=m[k] for p,k in ((exe,"nativeExecutableSha256"),(src,"nativeSourceSha256"),(build,"nativeBuildSha256"))):raise ValueError("local fixed Hydra executable/source/build differs")
 if digest_file(verify)!=provider["verifierSha256"]:raise ValueError("local fixed Hydra verifier differs")
 inspect_archive(bundle,m)
 # Workroot paths match the proven native verifier. Archive members cannot
 # choose interpreter, executable or path. No raw color enters this job.
 depth=work/"hydra-depth-only-input.zip"
 if not depth.exists():
  with zipfile.ZipFile(bundle) as z:
   a=next(x for x in m["files"] if x["name"]=="input/hydra-depth-only-input.zip")
   with z.open(a["name"]) as f:receive_atomic(f,a["bytes"],a["sha256"],depth)
 if digest_file(depth)!=m["sourceArchiveSha256"]:raise ValueError("local verified depth archive differs")
 extracted=work/"verified-depth"
 if not extracted.exists():
  with tempfile.TemporaryDirectory(prefix=".hydra-depth-",dir=work) as td:
   pending=P(td)/"verified";pending.mkdir()
   with zipfile.ZipFile(depth) as z:
    d=inspect_depth_archive(z,m)
    for row in d["views"]:
     p=pending/row["rasterFile"]
     with z.open(row["rasterFile"]) as f,p.open("xb") as dst:stream_copy(f,dst,row["width"]*row["height"]*4,row["rasterSha256"])
    (pending/"frames.tsv").write_bytes(z.read("frames.tsv"))
    (pending/"manifest.json").write_text(json.dumps(d))
   pending.rename(extracted)
 else:
  cached=read(extracted/"manifest.json")
  if digest_file(extracted/"manifest.json")!=m["sourceManifestSha256"] or digest_file(extracted/"frames.tsv")!=cached["framesSha256"]:raise ValueError("cached calibrated Hydra manifest/timeline changed")
  for row in cached["views"]:
   if digest_file(extracted/row["rasterFile"])!=row["rasterSha256"]:raise ValueError("cached Hydra depth changed")
 out=work/"actual-output";out.mkdir(exist_ok=True)
 if not (out/"receipt.json").is_file():
  if not (out/"native-dsg.json").is_file():
   with (work/"actual-native.log").open("wb") as log:subprocess.run([str(exe),str(extracted),str(out)],stdout=log,stderr=subprocess.STDOUT,check=True)
  # The existing verifier expects these local trusted provider paths. Symlink
  # only fixed local binaries, never archive entries. Public source/config copied.
  (work/"build").mkdir(exist_ok=True)
  link=work/"build/native_depth_room"
  if not link.exists():link.symlink_to(exe)
  if link.resolve()!=exe.resolve():raise ValueError("fixed verifier binary link differs")
  for p,q in ((src,work/"run.cpp"),(build,work/"CMakeLists.txt")):
   if not q.exists():shutil.copyfile(p,q)
   if digest_file(q)!=digest_file(p):raise ValueError("fixed verifier source differs")
  subprocess.run([str(python),"-B",str(verify),"--root",str(work)],check=True)
 inner=work/"hydra-result.zip"
 if not inner.exists():
  log=out/"native-log.txt"
  if not log.exists():log=work/"actual-native.log"
  with zipfile.ZipFile(inner,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
   z.write(out/"receipt.json","receipt.json");z.write(out/"native-dsg.json","native-dsg.json");z.write(log,"native-log.txt")
 with zipfile.ZipFile(inner) as z:inspect_native_result(z,m)
 rm={k:m[k] for k in ("phase","jobId","captureSession",*KEYS)};rm["bundleSha256"]=digest_file(bundle)
 tmp=work/"result.pending.zip";_write_bundle(tmp,{"output/hydra-result.zip":inner},rm);inspect_archive(tmp,m,True);tmp.rename(result)
 return result

def enqueue_hydra(job,depth,provider,replay_only=False):
 job=P(job).resolve();bundle=package_hydra(job,depth,provider,job/"native-hydra-offload")
 m=inspect_archive(bundle);p=job/"native-hydra-offload.json"
 if p.is_file():
  prior=read(p)
  if prior.get("jobId")==m["jobId"]:
   if prior["bundleSha256"]!=digest_file(bundle) or prior.get("replayOnly",False)!=bool(replay_only):raise ValueError("queued Hydra bundle or replay scope changed")
   return prior
 q={"phase":PHASE,"state":"queued","jobId":m["jobId"],"sourceJobSha256":m["sourceJobSha256"],"sourceDepthReceiptSha256":m["sourceDepthReceiptSha256"],"candidateFrameSha256":m["candidateFrameSha256"],"bundleName":bundle.name,"bundleSha256":digest_file(bundle),"bundleBytes":bundle.stat().st_size,"created":time.time(),"replayOnly":bool(replay_only)}
 _atomic_json(p,q);return q

def _atomic_json(p,x):
 p=P(p)
 with tempfile.TemporaryDirectory(prefix=".hydra-status-",dir=p.parent) as td:
  tmp=P(td)/"status.json";tmp.write_bytes(canonical(x)+b"\n");tmp.replace(p)

def dispatch_pending(state_root,serve,dry_run=False):
 state=P(state_root).resolve();root=state/"room-captures";pending=[]
 for path in root.glob("*/reconstruction/*/native-dense-candidates/*/native-hydra-offload.json"):
  try:
   q=read(path)
   if q["phase"]==PHASE and q["state"] in ("queued","awaiting-enrolled-worker") and path.resolve().is_relative_to(root):pending.append((q["created"],path,q))
  except (OSError,ValueError,KeyError):continue
 if not pending:return None
 _,p,q=min(pending,key=lambda v:v[0]);job=p.parent;bundle=job/"native-hydra-offload"/q["bundleName"]
 if not bundle.resolve().is_relative_to((job/"native-hydra-offload").resolve()) or digest_file(bundle)!=q["bundleSha256"] or bundle.stat().st_size!=q["bundleBytes"]:raise ValueError("queued Hydra input changed")
 m=inspect_archive(bundle)
 if m["sourceJobSha256"]!=digest_file(job/"job.json") or m["jobId"]!=q["jobId"]:raise ValueError("queued Hydra source identity")
 if dry_run:return {"state":"would-dispatch-native-hydra","jobId":q["jobId"]}
 packet=serve(bundle)
 if not packet:
  q.update(state="awaiting-enrolled-worker",lastAttempt=time.time());_atomic_json(p,q);return {"state":q["state"],"jobId":q["jobId"]}
 r=packet["result"];archive=P(r["archive"])
 if r["state"]!="native-hydra-candidate-ready" or not archive.resolve().is_relative_to(bundle.parent.resolve()) or digest_file(archive)!=r["archiveSha256"] or archive.stat().st_size!=r["archiveBytes"]:raise ValueError("returned Hydra archive mismatch")
 proof=inspect_archive(archive,m,True)
 if proof["bundleSha256"]!=digest_file(bundle):raise ValueError("returned Hydra input differs")
 # Existing exact importer expects the original inner depth archive at the job.
 # It independently validates the same registered frame and native graph receipt.
 provider_root=P(__file__).resolve().parents[1]/"hydra-room-provider";sys.path.insert(0,str(provider_root))
 try:
  from import_native_result import ingest
  with tempfile.TemporaryDirectory(prefix=".hydra-return-",dir=job) as td:
   inner=P(td)/"hydra-result.zip";a=proof["files"][0]
   with zipfile.ZipFile(archive) as z,z.open(a["name"]) as f:receive_atomic(f,a["bytes"],a["sha256"],inner)
   if q.get("replayOnly"):
    with zipfile.ZipFile(inner) as z:
     new=inspect_native_result(z,m);native_sha=digest_bytes(z.read("native-dsg.json"))
    original=job.parents[1]/"hydra-room-place-candidates"/new["candidateKey"]/"receipt.json"
    old=read(original)
    if old["identity"]!=new["identity"] or old["isAuthoritative"] or old["mapModified"]:raise ValueError("retained Hydra replay source differs")
    old_graph=original.parent/"native-dsg.json";old_art=next(x for x in old["artifacts"] if x["name"]=="native-dsg.json")
    if digest_file(old_graph)!=old_art["sha256"]:raise ValueError("retained native graph changed")
    same=old_art["sha256"]==native_sha and all(old[k]==new[k] for k in ("rooms","places","edges","sourceViews","validDepthPixels","tsdfBlocks"))
    # Always preserve incumbent receipt; this explicit replay is diagnostics only.
    found={"receipt":str(original),"sha256":digest_file(original),"rooms":new["rooms"],"places":new["places"],"edges":new["edges"],"replayVerified":same,"returnedNativeGraphSha256":native_sha}
   else:found=ingest(job,inner)
 finally:sys.path.pop(0)
 q.update(state="native-hydra-candidate-ready" if not q.get("replayOnly") or found.get("replayVerified") else "native-hydra-replay-different",lastAttempt=time.time(),receipt=found["receipt"],receiptSha256=found["sha256"],rooms=found["rooms"],places=found["places"],returnedArchiveSha256=digest_file(archive))
 if q.get("replayOnly"):q.update(replayVerified=found["replayVerified"],returnedNativeGraphSha256=found["returnedNativeGraphSha256"])
 _atomic_json(p,q)
 return {"state":q["state"],"jobId":q["jobId"],"receipt":found["receipt"],"sha256":found["sha256"],"rooms":found["rooms"],"places":found["places"],"replayVerified":found.get("replayVerified")}

