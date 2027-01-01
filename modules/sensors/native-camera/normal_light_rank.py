"""Bounded measured covisibility retrieval; no model inference or pose publication."""
import sys,os,json,time,zipfile,hashlib
os.environ["OMP_NUM_THREADS"]="1";os.environ["OPENBLAS_NUM_THREADS"]="1"
from pathlib import Path
import numpy as np,cv2
from normal_light_reference_bank import catalog,ROOT,ALIGN,sha
cv2.setNumThreads(1)
STATE=ROOT.parent
def healthy():
 try:
  q=json.loads((STATE/"perception-health.json").read_text(encoding="utf-8-sig"))
  return q["cpu"]["utilizationPct"]<83 and q["ram"]["availableMiB"]>=1800 and all(s["feedFresh"] for s in q["sources"].values())
 except (OSError,ValueError,KeyError,TypeError):return False
def rank_by_visibility(matches,bank,records,shape):
 h,w=shape[:2];r=[]
 for name,entry in bank.items():
  visible=records[name]["pointIds"];shared=[m for m in matches if m["id"] in visible]
  cells=len(set((min(3,int(m["xy"][0]*4/w)),min(3,int(m["xy"][1]*4/h))) for m in shared))
  r.append({"referenceId":entry["referenceId"],"scanView":entry["scanView"],"referenceBank":"normal-light","name":name,"sharedMeasuredLandmarks":len(shared),"queryCoverageCells":cells,"medianDescriptorRatio":float(np.median([m["ratio"] for m in shared])) if shared else None})
 return sorted(r,key=lambda q:(q["sharedMeasuredLandmarks"]*min(1,q["queryCoverageCells"]/5),q["queryCoverageCells"],q["sharedMeasuredLandmarks"]),reverse=True)
def main():
 if not healthy():print(json.dumps({"state":"deferred-box-sensing-load"}));return
 qpath=Path(sys.argv[1]);out=Path(sys.argv[2]);start=time.monotonic()
 bank,records,_=catalog()
 with zipfile.ZipFile(qpath) as z:
  q=json.loads(z.read("manifest.json"))["queries"][0];b=z.read(q["file"]);assert sha(b)==q["sha256"]
 im=cv2.imdecode(np.frombuffer(b,np.uint8),cv2.IMREAD_GRAYSCALE);h,w=im.shape;scale=min(960/w,720/h,1);im=cv2.resize(im,(round(w*scale),round(h*scale)),interpolation=cv2.INTER_AREA)
 kp,d=cv2.SIFT_create(nfeatures=1800,contrastThreshold=.015).detectAndCompute(im,None)
 if d is None:print(json.dumps({"state":"no-query-features"}));return
 if not healthy():print(json.dumps({"state":"deferred-box-sensing-load"}));return
 p=ROOT/"map-descriptors-normal-light-v1.npz"
 with np.load(p,allow_pickle=False) as db:descriptors=db["descriptors"];ids=db["ids"]
 flann=cv2.FlannBasedMatcher(dict(algorithm=1,trees=4),dict(checks=40));flann.add([descriptors]);flann.train()
 if not healthy():print(json.dumps({"state":"deferred-box-sensing-load"}));return
 matches=flann.knnMatch(d,k=6);unique={}
 for i,arr in enumerate(matches):
  if not arr:continue
  best=arr[0];pid=int(ids[best.trainIdx]);alt=next((m for m in arr[1:] if int(ids[m.trainIdx])!=pid),None)
  if alt is None or alt.distance<=0:continue
  ratio=float(best.distance/alt.distance)
  if ratio>.81:continue
  m={"id":pid,"xy":list(kp[i].pt),"ratio":ratio}
  if pid not in unique or ratio<unique[pid]["ratio"]:unique[pid]=m
 ranked=rank_by_visibility(list(unique.values()),bank,records,im.shape)
 # A ranking may be weak; no pose claim. Candidate downstream still must pass exact depth and withheld geometry gates.
 result={"state":"retrieval-only-not-geometry","sourceId":q["sourceId"],"frameSha256":q["sha256"],"observedAt":q["observedAt"],"referenceBank":"normal-light","mapFrameSha256":sha((ROOT/"reference-display-transform.json").read_bytes()),"alignmentSha256":sha(ALIGN.read_bytes()),"knownReferenceCount":len(bank),"queryFeatures":len(kp),"matchedUniqueMeasuredLandmarks":len(unique),"rankedDepthSupportedReferences":ranked[:8],"elapsedSeconds":time.monotonic()-start,"worldGeometryEligible":False}
 out.write_text(json.dumps(result,separators=(",",":"),allow_nan=False));print(json.dumps(result))
if __name__=="__main__":main()

