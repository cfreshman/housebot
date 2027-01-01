import os,sys,time,json,hashlib
os.environ["OMP_NUM_THREADS"]="1";os.environ["OPENBLAS_NUM_THREADS"]="1"
from pathlib import Path
from datetime import datetime
import cv2,numpy as np
cv2.setNumThreads(1)
from initial_camera_calibration import STATE
from local_clip_broker import samples
from browser_sensor_registry import sources
def recent(rec):
 t=datetime.fromisoformat(rec["lastReceivedAt"]).timestamp()
 rows=samples(STATE,rec["id"],t-1.8,t+.15,"video-frame")
 if not rows:raise ValueError("no exact retained source frame")
 return rows[-1]
def verified_gray(row):
 t,m,raw=row
 assert hashlib.sha256(raw).hexdigest()==m["sha256"]
 a=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_GRAYSCALE)
 return cv2.resize(a,(640,360),interpolation=cv2.INTER_AREA)
def compare(old,new,flip=False):
 a=verified_gray(old);b=verified_gray(new);b=cv2.flip(b,1) if flip else b
 orb=cv2.ORB_create(nfeatures=1200,fastThreshold=12)
 ka,da=orb.detectAndCompute(a,None);kb,db=orb.detectAndCompute(b,None)
 if da is None or db is None:return {"state":"insufficient-feature-evidence"}
 matcher=cv2.BFMatcher(cv2.NORM_HAMMING)
 fwd=matcher.knnMatch(da,db,k=2);rev=matcher.knnMatch(db,da,k=2)
 back={m.queryIdx:m.trainIdx for m,n in rev if m.distance<.78*n.distance}
 ms=[(m.queryIdx,m.trainIdx) for m,n in fwd if m.distance<.78*n.distance and back.get(m.trainIdx)==m.queryIdx]
 if len(ms)<12:return {"state":"insufficient-reciprocal-matches","matches":len(ms)}
 x=np.array([ka[i].pt for i,j in ms]);y=np.array([kb[j].pt for i,j in ms])
 test=np.array([int.from_bytes(hashlib.blake2s(f"{int(u)//40}:{int(v)//40}".encode(),digest_size=2).digest(),"big")%4==0 for u,v in x]);tr=~test
 if tr.sum()<8 or test.sum()<5:return {"state":"insufficient-independent-spatial-support","matches":len(ms),"train":int(tr.sum()),"heldout":int(test.sum())}
 H,mask=cv2.findHomography(x[tr],y[tr],cv2.USAC_MAGSAC,3,confidence=.999,maxIters=1500)
 if H is None:return {"state":"no-geometric-view-equivalence","matches":len(ms)}
 p=cv2.perspectiveTransform(x[:,None,:],H)[:,0];e=np.linalg.norm(p-y,axis=1)
 grid=np.stack(np.meshgrid([40,320,600],[30,180,330]),axis=-1).reshape(-1,2).astype(np.float32)
 moved=cv2.perspectiveTransform(grid[:,None,:],H)[:,0];disp=np.linalg.norm(moved-grid,axis=1)
 ok=(e<3)
 test_count=int((ok&test).sum());train_count=int((ok&tr).sum());cells=len(set((int(u)//160,int(v)//90) for u,v in x[ok&test]))
 eq=test_count>=6 and test_count/test.sum()>=.5 and cells>=3 and float(np.median(disp))<12
 return {"state":"same-view-corroborated-not-rig-proof" if eq else "view-equivalence-unverified","mutualDescriptorMatches":len(ms),"train":int(tr.sum()),"trainInliers":train_count,"heldout":int(test.sum()),"heldoutInliers":test_count,"heldoutCells":cells,"heldoutMedianReprojectionPx":float(np.median(e[ok&test])) if test_count else None,"medianNearIdentityGridDisplacementPx":float(np.median(disp)),"maxGridDisplacementPx":float(np.max(disp)),"sourceImagesComparedAt640x360":True}
oldid,newid=sys.argv[1:3]
rec={s["id"]:s for s in sources(STATE,"camera")}
a,b=recent(rec[oldid]),recent(rec[newid])
result={"oldSource":oldid,"newSource":newid,"oldFrame":{k:a[1].get(k) for k in ["observedAt","sha256","width","height","captureClock","parentSha256","packetIdentity"]},"newFrame":{k:b[1].get(k) for k in ["observedAt","sha256","width","height","captureClock","parentSha256","packetIdentity"]},"identityMetadata":{"oldTransport":rec[oldid]["transport"],"newTransport":rec[newid]["transport"],"oldSize":[rec[oldid]["width"],rec[oldid]["height"]],"newSize":[rec[newid]["width"],rec[newid]["height"]],"browserOpaqueKeyNotPhysicalDeviceProof":True},"visual":compare(a,b),"mirrorDiagnostic":compare(a,b,True),"poseTransferAuthorized":False}
print(json.dumps(result),flush=True)

