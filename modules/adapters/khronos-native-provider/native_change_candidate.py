#!/usr/bin/env python3
"""Native Khronos evidence product for the existing completed-scan mapping pipeline.
Input is calibrated, chronology-partitioned local evidence; output is an immutable
candidate product, not an additional map or canonical knowledge database.
"""
import argparse,csv,hashlib,json,pathlib,subprocess,tempfile,collections,datetime,os
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def canonical(obj):return json.dumps(obj,sort_keys=True,separators=(",",":")).encode()
def verify_input(p):
 r=json.loads((p/"receipt.json").read_text())
 for n,key in [("frames.tsv","framesFileSha256"),("queries.tsv","queriesFileSha256")]:
  if sha(p/n)!=r[key]:raise ValueError("input digest mismatch: "+n)
 for v in r["views"]:
  f=(p/v["geometryFile"]).resolve()
  if not f.is_relative_to(p) or sha(f)!=v["geometrySha256"] or f.stat().st_size!=v["validRays"]*12:raise ValueError("modified ray evidence")
 return r
def export_candidate(prepared,product_root,executable,profiles=("default","M36"),wsl_distro=None,wsl_library_path=None):
 prepared=pathlib.Path(prepared).resolve();product_root=pathlib.Path(product_root).resolve();exe=str(executable) if wsl_distro else str(pathlib.Path(executable).resolve())
 flags=getattr(subprocess,"CREATE_NO_WINDOW",0)
 prefix=["wsl.exe","-d",wsl_distro,"--"] if wsl_distro else []
 def provider_path(path):
  if not wsl_distro:return str(path)
  return subprocess.check_output(prefix+["wslpath","-a",path.as_posix()],text=True,creationflags=flags).strip()
 if wsl_distro:
  subprocess.run(prefix+["test","-x",exe],check=True,creationflags=flags)
  exe_sha=subprocess.check_output(prefix+["sha256sum",exe],text=True,creationflags=flags).split()[0]
 else:exe_sha=sha(pathlib.Path(exe))
 native_prefix=prefix+(["env","LD_LIBRARY_PATH="+wsl_library_path] if wsl_distro and wsl_library_path else [])
 r=verify_input(prepared)
 evidence={"schema":1,"algorithm":"Khronos v1 published native ray background change detection","upstreamCommit":"63faadde6ed92220e78fb2f6ca86dcc54bb5cf9e","inputReceiptSha256":sha(prepared/"receipt.json"),"candidateFrameSha256":r["candidateFrameSha256"],"inputSourceDepthSha256":r["sourceDepthReceiptSha256"],"inputGroupMapSha256":r["groupMapSha256"],"captureManifestSha256":r["captureManifestSha256"],"priorCaptureUpperBoundUnixMs":r["priorCaptureUpperBoundUnixMs"],"latestCaptureCreatedUnixMs":r["latestCaptureCreatedUnixMs"],"latestCaptureFinishedUnixMs":r["latestCaptureFinishedUnixMs"],"profiles":list(profiles),"nativeExecutableSha256":exe_sha,"provider":{"kind":"wsl-local-native" if wsl_distro else "local-native","distribution":wsl_distro,"libraryPath":wsl_library_path}}
 key=hashlib.sha256(canonical(evidence)).hexdigest();product_root.mkdir(parents=True,exist_ok=True);dst=product_root/key
 if dst.exists():
  d=json.loads((dst/"receipt.json").read_text())
  if d["evidence"]!=evidence or any(sha(dst/f["file"])!=f["sha256"] for f in d["artifacts"]):raise ValueError("immutable candidate evidence mismatch")
  return dst/"receipt.json"
 with tempfile.TemporaryDirectory(prefix=".khronos-product-",dir=product_root) as td:
  t=pathlib.Path(td);summary={};artifacts=[]
  ids=[l.split()[0] for l in (prepared/"queries.tsv").read_text().splitlines()]
  for profile in profiles:
   result=t/(profile+"-states.tsv");log=t/(profile+".log")
   with log.open("w") as f:subprocess.run(native_prefix+[exe,provider_path(prepared),provider_path(result),profile],stdout=f,stderr=subprocess.STDOUT,check=True,creationflags=flags)
   with result.open() as f:rows=list(csv.DictReader(f,delimiter="\t"))
   if len(rows)!=len(ids) or any(row["point_id"]!=ids[i] for i,row in enumerate(rows)):raise ValueError("native query identity mismatch")
   groups=collections.defaultdict(collections.Counter);evidence_counts=collections.Counter()
   for row in rows:
    st=row["native_state"];groups[row["group"]][st]+=1
    if not int(row["present_rays"]) and not int(row["absent_rays"]):
     evidence_counts["noPresentOrAbsentEvidence"]+=1
     evidence_counts["occluded" if int(row["occluded_rays"]) else "noCoverage"]+=1
     if st!="unobserved":evidence_counts["unexpectedClassWithoutEvidence"]+=1
   summary[profile]={"nativeClassifications":{k:dict(v) for k,v in groups.items()},"observationCoverage":dict(evidence_counts),"queryCount":len(rows)}
   for f in (result,log):artifacts.append({"file":f.name,"sha256":sha(f),"bytes":f.stat().st_size})
  d={"schema":1,"kind":"native-temporal-map-evidence","candidateKey":key,"status":"candidate-only","isAuthoritative":False,"mapModified":False,"processedAt":datetime.datetime.now(datetime.timezone.utc).isoformat(),"coordinateFrame":r["coordinateFrame"],"captureTime":None,"evidence":evidence,"preparedEvidencePath":str(prepared),"nativeEvidence":summary,"observedClassMeaning":{"persistent":"native surface persistence evidence","absent":"native contradicting-ray evidence, not verified object deletion","unobserved":"partial scan provides no sufficient current evidence; prior geometric coverage remains historical"},"artifacts":artifacts}
  (t/"receipt.json").write_text(json.dumps(d,indent=2)+"\n");t.rename(dst)
 return dst/"receipt.json"
def main():
 p=argparse.ArgumentParser();p.add_argument("--prepared",type=pathlib.Path,required=True);p.add_argument("--product-root",type=pathlib.Path,required=True);p.add_argument("--executable",required=True);p.add_argument("--wsl-distro");p.add_argument("--wsl-library-path");a=p.parse_args();q=export_candidate(a.prepared,a.product_root,a.executable,wsl_distro=a.wsl_distro,wsl_library_path=a.wsl_library_path);print(q)
if __name__=="__main__":main()
