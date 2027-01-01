#!/usr/bin/env python3
"""Execute verified native Khronos ChangeMerger candidate on existing local mesh inputs.
No new watcher, no canonical authority. No source archive modification.
"""
import argparse,datetime,hashlib,json,pathlib,subprocess,csv,collections,tempfile
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def read(p):return json.loads(p.read_text())
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def header_counts(path):
 counts={}
 with path.open("rb") as f:
  for _ in range(40):
   l=f.readline().decode("ascii").strip()
   if l.startswith("element "):_,k,n=l.split();counts[k]=int(n)
   if l=="end_header":return counts
 raise ValueError("native PLY header invalid")
def run(a):
 inp=read(a.mesh_input/"receipt.json");r=read(a.rays/"receipt.json");cfg=read(a.provider)
 if inp["currentRayInputReceiptSha256"]!=sha(a.rays/"receipt.json") or inp["candidateFrameSha256"]!=r["candidateFrameSha256"]:raise ValueError("same native ray evidence mismatch")
 for file,key in [("old-mesh.bin","oldMeshBinarySha256"),("current-mesh.bin","currentMeshBinarySha256")]:
  if sha(a.mesh_input/file)!=inp[key]:raise ValueError("prepared mesh changed")
 identity={"meshInputSha256":sha(a.mesh_input/"receipt.json"),"rayInputSha256":sha(a.rays/"receipt.json"),"nativeMeshExecutableSha256":cfg["sha256"],"profile":a.profile,"candidateFrameSha256":r["candidateFrameSha256"]};key=hashlib.sha256(canonical(identity)).hexdigest();prod=a.output_root;prod.mkdir(parents=True,exist_ok=True);dest=prod/key
 if dest.exists():
  old=read(dest/"receipt.json")
  if old["identity"]!=identity or any(sha(dest/x["name"])!=x["sha256"] for x in old["artifacts"]):raise ValueError("existing candidate receipt mismatch")
  print(dest/"receipt.json");return
 with tempfile.TemporaryDirectory(prefix=".native-mesh-composition-",dir=prod) as td:
  path=pathlib.Path(td);out=path/"result";out.mkdir();log=out/"native.log"
  # The local verified wrapper performs WSL path conversion once inside the native runtime.
  with log.open("w") as f:
   args=[a.rays.resolve().as_posix(),(a.mesh_input/"old-mesh.bin").resolve().as_posix(),(a.mesh_input/"current-mesh.bin").resolve().as_posix(),out.resolve().as_posix(),a.profile,str(inp["oldPriorObservationUpperBoundNs"])]
   if cfg.get("wslDistro"):
    command=["wsl.exe","-d",cfg["wslDistro"],"--","bash",cfg["wrapper"],cfg["executable"],cfg["libraryPath"],cfg["sha256"],*args]
   else:
    exe=pathlib.Path(cfg["executable"]).resolve()
    if sha(exe)!=cfg["sha256"]:raise ValueError("local native executable digest mismatch")
    command=[str(exe),*args]
   subprocess.run(command,stdout=f,stderr=subprocess.STDOUT,check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)|getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
  rows=list(csv.DictReader((out/"historical-vertex-native-states.tsv").open(),delimiter="\t"))
  if len(rows)!=inp["oldCandidateVertices"] or any(int(x["vertex_index"])!=i for i,x in enumerate(rows)):raise ValueError("native state source order mismatch")
  counts=collections.Counter(x["native_state"] for x in rows);retained=header_counts(out/"historical-unobserved-retained.ply");composed=header_counts(out/"composed-native-candidate.ply")
  if retained["vertex"]!=counts["unobserved"] or composed["vertex"]!=retained["vertex"]+inp["currentVertices"] or composed["face"]!=retained["face"]+inp["currentFaces"]:raise ValueError("native mesh append inconsistency")
  artifacts=[{"name":x.name,"sha256":sha(x),"bytes":x.stat().st_size} for x in out.iterdir() if x.is_file()]
  rec={"schema":1,"kind":"native-khronos-current-historical-composition-candidate","candidateKey":key,"isAuthoritative":False,"mapModified":False,"status":"candidate-only","identity":identity,"processedAt":datetime.datetime.now(datetime.timezone.utc).isoformat(),"input":inp,"nativeAlgorithm":"Published native Khronos RayBackgroundChangeDetector + ChangeMerger + Spark DSG Mesh.append; old historical simplified display mesh only","nativeHistoricalStates":dict(counts),"historicalUnobservedRetained":retained,"currentMeasuredSurface":{"vertex":inp["currentVertices"],"face":inp["currentFaces"]},"composed":composed,"scope":"Native merger removes absent and duplicated persistent prior candidate vertices; all native unobserved candidate vertices retained; faces crossing removed vertices can disappear. Original full historical mesh and exact current native surface remain separately unchanged; no per-original-vertex claim or canonical room deletion.","artifacts":artifacts}
  (out/"receipt.json").write_text(json.dumps(rec,indent=2)+"\n");out.rename(dest)
 print(dest/"receipt.json");print(json.dumps({k:rec[k] for k in ("nativeHistoricalStates","historicalUnobservedRetained","currentMeasuredSurface","composed","mapModified")}))
def main():
 p=argparse.ArgumentParser()
 for n in ("mesh-input","rays","provider","output-root"):p.add_argument("--"+n,type=pathlib.Path,required=True)
 p.add_argument("--profile",choices=("default","M36"),required=True);a=p.parse_args();run(a)
if __name__=="__main__":main()
