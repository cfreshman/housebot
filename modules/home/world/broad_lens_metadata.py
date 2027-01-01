"""Validate same-mount broad registration metadata after independently measured PnP.
No geometry changes or alternate-lens cache rebasing."""
import datetime as dt, hashlib, json, time
from pathlib import Path
import cv2,numpy as np
from camera_motion import CameraMotion
def digest(b):return hashlib.sha256(b).hexdigest()
def stamp(s):return dt.datetime.fromisoformat(s).timestamp()
def read(p):return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def broad_epoch(e,source):
 return e.get("schema")==1 and e.get("source")==source and e.get("phase")=="settled" and e.get("requestedMode")==e.get("readbackMode")==3
def features(b):
 img=cv2.imdecode(np.frombuffer(b,np.uint8),0)
 if img is None:raise ValueError("invalid broad image")
 return cv2.resize(img,(960,540))
def optical_proof(current,reference):
 a,c=features(current),features(reference)
 detector=cv2.SIFT_create(nfeatures=3000,contrastThreshold=.012)
 ka,da=detector.detectAndCompute(a,None);kb,db=detector.detectAndCompute(c,None)
 if da is None or db is None:raise ValueError("no features")
 bf=cv2.BFMatcher();fw=bf.knnMatch(da,db,k=2);rv=bf.knnMatch(db,da,k=2)
 rev={x.queryIdx:x.trainIdx for x,y in rv if x.distance<.75*y.distance};pairs=[x for x,y in fw if x.distance<.75*y.distance and rev.get(x.trainIdx)==x.queryIdx]
 if len(pairs)<50:raise ValueError("insufficient distributed features")
 u=np.asarray([ka[x.queryIdx].pt for x in pairs],float);v=np.asarray([kb[x.trainIdx].pt for x in pairs],float)
 A,inliers=cv2.estimateAffinePartial2D(v,u,method=cv2.RANSAC,ransacReprojThreshold=5,maxIters=1500)
 if A is None or int(inliers.sum())<30:raise ValueError("no optical scale")
 scale=float(np.hypot(*A[:,0]));err=np.linalg.norm((u-v)*2,axis=1);ids=np.flatnonzero(err<=10)
 cells=len(set(map(tuple,np.minimum(3,(u[ids]/[960,540]*4).astype(int)))))
 if len(ids)<35 or len(ids)<.6*len(u) or cells<5 or abs(scale-1)>=.07:raise ValueError("broad reference mismatch")
 med=float(np.median(err[ids]));p90=float(np.percentile(err[ids],90))
 if med>4 or p90>8:raise ValueError("broad optical residual")
 return {"matches":len(pairs),"verified":len(ids),"cells":cells,"scale":scale,"medianNativePx":med,"p90NativePx":p90,"expectedScale":1.0}
def verified_metadata(base,source,cal,keyname,keybytes,meta,current,epoch,cache=None,clock=None):
 # The new keyframe is independently accepted by caller's measured PnP gate.
 if not broad_epoch(epoch,source) or cal.get("lensModel") or cal.get("heldoutBeforePnP") is not True:raise ValueError("not independently heldout broad registration")
 if digest(current)!=meta.get("sha256") or stamp(meta["observedAt"])<stamp(epoch["firstFreshFrameAt"]) or not -.1<=(time.time() if clock is None else clock)-stamp(meta["observedAt"])<=2.5:raise ValueError("not exact fresh broad frame")
 cache=cache or read(base/f"lens-cache-{source}.json")
 if cache.get("source")!=source or cache.get("schema")!=1 or cache["entries"]["3"].get("validated") is not True:raise ValueError("no verified cache anchor")
 anchor=cache["anchorLegacy"]["keyframe"];old=(base/anchor).read_bytes()
 if digest(old)!=cache["anchorImageSha256"]:raise ValueError("anchor SHA mismatch")
 x=CameraMotion(base)
 def f(z):return x.features(cv2.cvtColor(cv2.imdecode(np.frombuffer(z,np.uint8),cv2.IMREAD_COLOR),cv2.COLOR_BGR2RGB))
 w=x.compare(f(old),f(keybytes))
 if w.get("status")!="stable" or w.get("inliers",0)<100 or w.get("coverageCells",0)<6 or w.get("globalShiftPx640",99)>3:raise ValueError("new or unverified physical mount")
 q=optical_proof(current,keybytes)
 mount=dt.datetime.fromisoformat(cache["mountRevision"]).astimezone(dt.timezone.utc).isoformat()
 return {"validated":True,"epoch":epoch["epoch"],"requestedMode":3,"reportedMode":3,"mountRevision":mount,"opticalSignature":{"scale":1.0},"anchorKeyframe":keyname,"activationEvidence":{"source":source,"epoch":epoch["epoch"],"requestedMode":3,"reportedMode":3,"frameSha256":meta["sha256"],"frameObservedAt":meta["observedAt"],"opticalProof":q,"sameMountEvidence":{**w,"referenceA":anchor,"shaA":digest(old),"referenceB":keyname,"shaB":digest(keybytes)},"method":"current independently heldout broad PnP; same physical mount verified by distributed reference matches; alternate cached warp not revalidated"}}
