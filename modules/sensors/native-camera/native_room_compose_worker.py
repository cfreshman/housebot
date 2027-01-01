"""Native room composition job client used by the existing enrolled M1 worker.
The network connection callable is supplied by the installed camera worker:
its existing TLS certificate, trust pin, endpoint and schedule are unchanged.
This module exposes one fixed native job, not a shell or remote command API.
"""
import argparse,base64,hashlib,json,os,pathlib,subprocess,zipfile,shutil
from native_room_compose_transport import (
 PHASE, IDENTITY_KEYS, BOUND_KEYS, RESULT_FILES, OPTIONAL_RESULT, extract_verified
)
from native_enrolled_transport import (PHASES,codec,digest_file,inspect_archive,receive_atomic,require_digest,require_size,JOB)

def pull_bundle(conn,ready,spool):
 job=ready["jobId"];digest=require_digest(ready["bundleSha256"]);count=require_size(ready["bundleBytes"])
 if not JOB.fullmatch(job) or ready.get("phase") not in PHASES:raise ValueError("invalid native job announcement")
 spool=pathlib.Path(spool);spool.mkdir(parents=True,exist_ok=True);bundle=spool/(job+".zip")
 if not bundle.exists():
  c=conn()
  try:
   c.request("GET",f"/v1/calibration/{job}/bundle");r=c.getresponse()
   if r.status!=200 or int(r.getheader("Content-Length","0"))!=count:raise ValueError("native bundle length/status differs")
   receive_atomic(r,count,digest,bundle)
  finally:c.close()
 if bundle.stat().st_size!=count or digest_file(bundle)!=digest:raise ValueError("stored native input differs")
 m=inspect_archive(bundle)
 if m["jobId"]!=job or m["phase"]!=ready["phase"]:raise ValueError("native job announcement/content mismatch")
 return bundle,m

def run_fixed_native(bundle,m,spool,provider):
 """Local provider configuration is installed/operator-owned, never received over network."""
 spool=pathlib.Path(spool);job=m["jobId"];work=spool/job;work.mkdir(exist_ok=True)
 result=work/"result.zip"
 if result.is_file():
  v=inspect_archive(result,m,result=True)
  if v["bundleSha256"]!=digest_file(bundle):raise ValueError("cached native output mismatch")
  return result
 config=json.loads(pathlib.Path(provider["nativeConfig"]).read_text());exe=pathlib.Path(config["executable"])
 if config.get("wslDistro") or digest_file(exe)!=config["sha256"] or config["sha256"]!=m["nativeExecutableSha256"]:raise ValueError("fixed enrolled native provider executable differs")
 # Fixed local installed code, interpreter and dependencies. Packet fields only
 # bind geometry and chronology, never select code, commands or paths.
 for k in ("python","prepare","runner","nativeConfig","simplifier"):
  if not pathlib.Path(provider[k]).is_absolute() or not pathlib.Path(provider[k]).exists():raise ValueError("local native provider unavailable")
 input_dir=work/"input"
 if not input_dir.exists():extract_verified(bundle,input_dir,m)
 # Isolated released native Python dependencies, not the worker's global environment.
 env=dict(os.environ);env["PYTHONPATH"]=provider["simplifier"]+(os.pathsep+env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
 prep=work/"mesh-input"
 if not (prep/"receipt.json").is_file():
  if prep.exists():raise ValueError("incomplete native mesh prep; keep original evidence for recovery")
  prior=json.loads((input_dir/"historical/status.json").read_text())
  old_receipt=input_dir/"historical/source-composition-receipt.json"
  old_sha=next(a["sha256"] for a in m["files"] if a["name"]=="historical/mesh.ply")
  cmd=[provider["python"],"-B",provider["prepare"],"--prepared",str(input_dir/"rays"),
   "--old-mesh",str(input_dir/"historical/mesh.ply"),"--old-status",str(input_dir/"historical/status.json"),
   "--old-sha256",old_sha,"--normal-to-station",str(input_dir/"historical/normal-to-station-transform.json"),
   "--joint-to-station",str(input_dir/"current/joint-to-station-transform.json"),"--current-receipt",str(input_dir/"current/receipt.json"),
   "--prior-upper-ns",str(m["priorUpperNs"]),
   "--prior-bound-source",("Prior accepted current map capture finish; conservative upper bound, original native provenance retained." if m["historicalSourceKind"]=="accepted-current-map" else "Verified original measured prelatest surface observation upper bound, no per-vertex exact timestamp inferred."),
   "--simplifier-path",provider["simplifier"],"--target-faces","60000","--out",str(prep)]
  if old_receipt.is_file():cmd.extend(["--prior-composition-receipt",str(old_receipt)])
  with (work/"preparation.log").open("wb") as f:subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,check=True,env=env)
 products=work/"products"
 cmd=[provider["python"],"-B",provider["runner"],"--mesh-input",str(prep),"--rays",str(input_dir/"rays"),
      "--provider",provider["nativeConfig"],"--output-root",str(products),"--profile","M36"]
 with (work/"native.log").open("wb") as f:subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,check=True,env=env)
 found=list(products.glob("*/receipt.json"))
 if len(found)!=1:raise ValueError("expected one exact native composition result")
 comp=found[0].parent
 files={"product/"+p.name:p for p in comp.iterdir() if p.is_file()}
 for name in ("receipt.json","original-to-qem-candidate-vertex.npy","native-qem-collapses.npy"):
  p=prep/name
  if p.is_file():files["historical-preparation/"+name]=p
 if not RESULT_FILES<=set(files) or not set(files)<=RESULT_FILES|OPTIONAL_RESULT:raise ValueError("unexpected native output members")
 manifest={k:m[k] for k in ("jobId","phase","profile",*IDENTITY_KEYS,*BOUND_KEYS)}
 manifest.update(bundleSha256=digest_file(bundle),files=[{"name":name,"sha256":digest_file(p),"bytes":p.stat().st_size} for name,p in files.items()])
 if shutil.disk_usage(work).free<sum(p.stat().st_size for p in files.values()):raise OSError("insufficient native result storage")
 temp=work/"result.pending.zip"
 with zipfile.ZipFile(temp,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
  for name,p in files.items():z.write(p,name)
  z.writestr("manifest.json",json.dumps(manifest,sort_keys=True))
 inspect_archive(temp,m,result=True);temp.rename(result)
 return result

def upload_result(conn,m,bundle,result):
 digest=digest_file(result);n=result.stat().st_size
 proof=inspect_archive(result,m,result=True)
 if proof["bundleSha256"]!=digest_file(bundle):raise ValueError("native result input mismatch")
 tag="sha-256=:"+base64.b64encode(bytes.fromhex(digest)).decode("ascii")+":"
 c=conn()
 try:
  with result.open("rb") as f:
   c.request("POST",f"/v1/calibration/{m['jobId']}/result",f,{"Content-Type":"application/zip","Content-Length":str(n),"Content-Digest":tag})
   r=c.getresponse();body=r.read(65537)
   if len(body)>65536 or r.status!=200 or json.loads(body).get("accepted") is not True:raise ValueError("native result not acknowledged")
  return {"phase":m["phase"],"jobId":m["jobId"],"state":"native-candidate-returned","archiveSha256":digest,"archiveBytes":n}
 finally:c.close()

def handle_ready(conn,ready,spool,provider):
 bundle,m=pull_bundle(conn,ready,spool)
 result=run_fixed_native(bundle,m,spool,provider) if m["phase"]==PHASE else codec(m["phase"]).run_fixed_native(bundle,m,spool,provider)
 return upload_result(conn,m,bundle,result)

