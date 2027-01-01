"""One exact verified normal-light reference image + depth for a future scoped local calibration job."""
import json,sys,zipfile,io,uuid,hashlib
from pathlib import Path
import numpy as np
from normal_light_reference_bank import catalog,validate,points,IMG,sha
BASE=Path(__file__).parent
def main():
 bank,rec,_=catalog();ident=sys.argv[1];name=next(n for n,x in bank.items() if x["referenceId"]==ident)
 diag,geo=validate(name,bank,rec,points());assert geo and diag["eligibleForDenseTransfer"]
 d,c,K,E,A=geo;buf=io.BytesIO();np.savez_compressed(buf,depth=d,confidence=c,K=K,E=E,newToOld=A);data=buf.getvalue();img=(IMG/name).read_bytes();assert sha(img)==diag["referenceSha256"]
 job=uuid.uuid4().hex;dest=BASE/"offload-bundles"/f"{job}.zip"
 m={"jobId":job,"referenceBank":"normal-light","referenceId":ident,"scanView":diag["scanView"],"referenceSha256":sha(img),"referenceBytes":len(img),"depthSha256":sha(data),"depthBytes":len(data),"mapFrameSha256":diag["mapFrameSha256"],"alignmentSha256":diag["alignmentSha256"],"depthValidation":diag}
 with zipfile.ZipFile(dest,"w",compression=zipfile.ZIP_STORED) as z:z.writestr("reference.jpg",img);z.writestr("metric-depth.npz",data);z.writestr("manifest.json",json.dumps(m,separators=(",",":"),allow_nan=False))
 print(json.dumps({"jobId":job,"bundle":str(dest),"sha256":sha(dest.read_bytes()),"bytes":dest.stat().st_size,"depthValidation":diag}))
if __name__=="__main__":main()

