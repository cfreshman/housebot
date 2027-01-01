"""Create one fixed local-only rank job from measured descriptor bank and current exact source frame."""
import sys,os,json,time,zipfile,uuid,hashlib,subprocess
from pathlib import Path
from normal_light_reference_bank import catalog,ROOT,ALIGN,MODEL,sha
BASE=Path(__file__).parent
def file_sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for x in iter(lambda:f.read(1024*1024),b""):h.update(x)
 return h.hexdigest()
def main():
 source=sys.argv[1]
 p=subprocess.run([sys.executable,str(BASE/"create_fresh_query_bundle.py"),source],capture_output=True,text=True,timeout=15)
 assert p.returncode==0
 q=json.loads(p.stdout.strip().splitlines()[-1])
 if q.get("state")!="bundle-ready":print(json.dumps(q));return
 qp=Path(q["bundle"]);bank,rec,alignment=catalog()
 catalog_data={"references":[{**x,"pointIds":sorted(rec[n]["pointIds"])} for n,x in bank.items()],"alignmentSha256":sha(ALIGN.read_bytes()),"mapFrameSha256":sha((ROOT/"reference-display-transform.json").read_bytes()),"modelImagesSha256":file_sha(MODEL/"images.txt"),"modelPointsSha256":file_sha(MODEL/"points3D.txt")}
 cb=json.dumps(catalog_data,separators=(",",":"),allow_nan=False).encode();idx=ROOT/"map-descriptors-normal-light-v1.npz"
 job=uuid.uuid4().hex;out=BASE/"offload-bundles"/f"{job}.zip"
 manifest={"jobId":job,"phase":"normal-light-covisibility-rank","sourceId":source,"frameSha256":q["query"]["sha256"],"mapFrameSha256":catalog_data["mapFrameSha256"],"alignmentSha256":catalog_data["alignmentSha256"],"referenceCount":len(bank),"files":{"descriptors.npz":{"sha256":file_sha(idx),"bytes":idx.stat().st_size},"catalog.json":{"sha256":sha(cb),"bytes":len(cb)},"query.zip":{"sha256":file_sha(qp),"bytes":qp.stat().st_size}}}
 with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_STORED) as z:
  z.write(idx,"descriptors.npz");z.write(qp,"query.zip");z.writestr("catalog.json",cb);z.writestr("manifest.json",json.dumps(manifest,separators=(",",":"),allow_nan=False))
 print(json.dumps({"state":"bundle-ready","jobId":job,"bundle":str(out),"bytes":out.stat().st_size,"sha256":file_sha(out),"referenceCount":len(bank),"query":q["query"],"indexSha256":manifest["files"]["descriptors.npz"]["sha256"]}))
if __name__=="__main__":main()

