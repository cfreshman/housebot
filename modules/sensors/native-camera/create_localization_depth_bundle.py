import os,sys,time,hashlib,json,uuid,io,zipfile
os.environ["OMP_NUM_THREADS"]="1";os.environ["OPENBLAS_NUM_THREADS"]="1"
from pathlib import Path
import numpy as np
from validate_dense_scan_depth import scan_depth,STATE
def sha(b):return hashlib.sha256(b).hexdigest()
parent="afb9957a1da7463ea25be13050c1d607";view=int(sys.argv[1])
base=STATE/"calibration"/"gecko-scan";ls=[l for l in (base/"retry-cross"/"exports"/"0"/"images.txt").read_text().splitlines() if not l.startswith("#")]
name=next(ls[i].split()[9] for i in range(0,len(ls)-1,2) if ls[i] and int(ls[i].split()[0])==view)
diag,geo=scan_depth(view)
if not diag["eligibleForDenseTransfer"]:raise ValueError("depth validation failed")
depth,conf,R,t,w,h,f,cx,cy,k,scale,offset=geo
buf=io.BytesIO();np.savez_compressed(buf,depth=depth,confidence=conf,R=R,t=t,referenceWidth=w,referenceHeight=h,focal=f,cx=cx,cy=cy,k1=k,scale=scale,offset=offset)
data=buf.getvalue();job=uuid.uuid4().hex
manifest={"jobId":job,"parentRetrievalJobId":parent,"scanView":view,"referenceSha256":sha((base/"frames"/name).read_bytes()),"mapFrameSha256":sha((base.parent/"reference-display-transform.json").read_bytes()),"depthSha256":sha(data),"depthBytes":len(data),"depthValidation":diag,"expiresUtc":time.time()+600}
path=Path(__file__).parent/"offload-bundles"/f"{job}.zip"
with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_STORED) as z:
 z.writestr("metric-depth.npz",data);z.writestr("manifest.json",json.dumps(manifest,separators=(",",":"),allow_nan=False))
print(json.dumps({"state":"depth-bundle-ready","jobId":job,"bundle":str(path),"sha256":sha(path.read_bytes()),"bytes":path.stat().st_size,"view":view,"referenceSha256":manifest["referenceSha256"],"depthValidation":diag}))
