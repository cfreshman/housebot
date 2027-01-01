#!/usr/bin/env python3
"""Completed-scan temporal evidence provider invoked by existing current_mapping_pipeline.
No watcher of its own; unavailable native provider is explicit, not a fabricated product.
"""
import argparse,hashlib,json,pathlib,subprocess,sys,tempfile
from prepare_native_job import prepare_job,sha
from native_change_candidate import export_candidate
def prepare_only(job,root,stride=4):
 """Existing exact calibrated geometry export only; never launch WSL."""
 job=pathlib.Path(job).resolve();root=pathlib.Path(root).resolve()
 dr=job/"calibrated-depth/plane-sweep-receipt.json"
 if not dr.is_file():return None
 key=hashlib.sha256((sha(dr)+":"+sha(job/"job.json")+":"+sha(pathlib.Path(__file__).with_name("prepare_native_job.py"))+":"+str(stride)).encode()).hexdigest();prep=job/("temporal-change-input-"+key)
 if not prep.exists():
  with tempfile.TemporaryDirectory(prefix=".temporal-change-input-",dir=job) as td:
   staged=pathlib.Path(td)/"input";prepare_job(job,root,pathlib.Path(__file__).resolve().parent.parent/"room-capture-index-20261231",staged,stride);staged.rename(prep)
 else:
  r=json.loads((prep/"receipt.json").read_text())
  if r["sourceDepthReceiptSha256"]!=sha(dr) or r["sourceJobSha256"]!=sha(job/"job.json") or r["rayRasterStride"]!=stride:raise ValueError("different immutable depth source")
 return prep

def run_job(job,root,provider_config,stride=4):
 job=pathlib.Path(job).resolve();root=pathlib.Path(root).resolve();config=pathlib.Path(provider_config).resolve()
 if not config.is_file():return {"phase":"native-change-provider-unavailable","detail":"No verified local native executable provider configured"}
 p=json.loads(config.read_text());exe=p["executable"];wsl=p.get("wslDistro")
 flags=getattr(subprocess,"CREATE_NO_WINDOW",0)
 if wsl:
  probe=subprocess.run(["wsl.exe","-d",wsl,"--","test","-x",exe],capture_output=True,creationflags=flags)
  if probe.returncode:return {"phase":"native-change-provider-unavailable","detail":"Configured WSL executable not available"}
  actual=subprocess.check_output(["wsl.exe","-d",wsl,"--","sha256sum",exe],text=True,creationflags=flags).split()[0]
 else:
  if not pathlib.Path(exe).is_file():return {"phase":"native-change-provider-unavailable","detail":"Configured native executable not available"}
  actual=sha(pathlib.Path(exe))
 if actual!=p["sha256"]:return {"phase":"native-change-provider-unavailable","detail":"Configured binary differs from verified native build"}
 dr=job/"calibrated-depth/plane-sweep-receipt.json"
 prep=prepare_only(job,root,stride)
 if prep is None:return {"phase":"native-change-awaiting-calibrated-depth"}
 receipt=export_candidate(prep,job.parents[1]/"temporal-change-candidates",exe,wsl_distro=wsl,wsl_library_path=p.get("libraryPath"))
 r=json.loads(receipt.read_text())
 if r["evidence"]["inputSourceDepthSha256"]!=sha(dr) or r["mapModified"]:raise ValueError("temporal product provenance mismatch")
 return {"phase":"native-change-candidate-ready","receipt":str(receipt),"sha256":sha(receipt),"authority":"candidate-evidence; no live map change"}
def main():
 p=argparse.ArgumentParser();p.add_argument("--job",type=pathlib.Path,required=True);p.add_argument("--root",type=pathlib.Path,required=True);p.add_argument("--provider",type=pathlib.Path);p.add_argument("--stride",type=int,default=4);p.add_argument("--prepare-only",action="store_true");a=p.parse_args()
 if a.prepare_only:
  prep=prepare_only(a.job,a.root,a.stride);print(json.dumps({"phase":"native-change-input-ready","prepared":str(prep)} if prep else {"phase":"native-change-awaiting-calibrated-depth"}));return
 if not a.provider:p.error("--provider required unless --prepare-only")
 print(json.dumps(run_job(a.job,a.root,a.provider,a.stride)))
if __name__=="__main__":main()
