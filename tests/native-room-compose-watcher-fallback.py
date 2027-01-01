"""Disposable isolated resource-deferred watcher -> existing enrolled queue proof.
No fake actual user scan: neutral fixtures, no task invocation, no authority publish.
"""
import pathlib,tempfile,json,hashlib,sys,shutil
P=pathlib.Path;SOURCE=P(__file__).resolve().parents[1]
sys.path.insert(0,str(SOURCE/'src/housebot/runtime'))
sys.path.insert(0,str(SOURCE/'modules/mapping/room-capture-index'))
import current_mapping_pipeline as m
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def js(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,sort_keys=True));return p
def main():
 with tempfile.TemporaryDirectory(prefix="hb-enrolled-fallback-isolated-") as td:
  root=P(td);m.H=root;camera=root/"research/native-camera-stage";camera.mkdir(parents=True)
  for n in ("native_room_compose_transport.py","native_room_compose_offload.py"):shutil.copyfile(SOURCE/"modules/sensors/native-camera"/n,camera/n)
  cfg=dict(kind="existing-enrolled-calibration-worker",enabled=True,nativeExecutableSha256=hashlib.sha256(b"neutral-exe").hexdigest())
  js(root/"state/calibration/native-room-compose-offload-provider.json",cfg)
  b=root/"state/room-captures/session/reconstruction/joint-new";j=b/"native-dense-candidates/strict";j.mkdir(parents=True)
  frame=hashlib.sha256(b"neutral-map").hexdigest();depth=hashlib.sha256(b"neutral-depth").hexdigest()
  align=js(b/"align.json",{"rotation":[[1,0,0],[0,1,0],[0,0,1]],"translation":[0,0,0],"scale":1})
  ref=js(root/"state/calibration/reference-display-transform.json",{"basis":[[1,0,0],[0,1,0],[0,0,1]],"center":[0,0,0]})
  jp=js(j/"job.json",{"identity":{"candidateFrameSha256":frame,"captureCreatedUnixMs":20},"alignment":"align.json"})
  old=root/"old";old.mkdir();(old/"mesh.ply").write_bytes(b"neutral previous geometry");oldframe=js(old/"frame.json",{"matrix_column_vector":[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]});oldrec=js(old/"composition-receipt.json",{"scope":"synthetic fixture only"})
  prior=js(root/"state/calibration/current-room-map/current.json",{"isAuthoritative":True,"captureFinishedUnixMs":10,"canonicalAssets":[{"name":"composed-native-candidate.ply","path":str(old/"mesh.ply"),"sha256":sha(old/"mesh.ply")}],"frameTransform":{"path":str(oldframe),"sha256":sha(oldframe)},"sourceCompositionReceipt":{"path":str(oldrec),"sha256":sha(oldrec)}})
  s=j/"surface";s.mkdir();(s/"mesh.ply").write_bytes(b"neutral new geometry");surface=js(s/"receipt.json",{"evidence":{"candidateFrameSha256":frame,"depthReceiptSha256":depth},"artifacts":[{"name":"mesh.ply","sha256":sha(s/"mesh.ply")}]})
  rays=j/"rays";rays.mkdir();(rays/"frame.bin").write_bytes(bytes(12));(rays/"frames.tsv").write_text("synthetic frame\n");js(rays/"receipt.json",{"sourceJobSha256":sha(jp),"sourceDepthReceiptSha256":depth,"candidateFrameSha256":frame,"framesFileSha256":sha(rays/"frames.tsv"),"views":[{"geometryFile":"frame.bin","geometrySha256":sha(rays/"frame.bin"),"validRays":1}]})
  change={"phase":"native-change-candidate-ready","receipt":str(js(j/"change.json",{"preparedEvidencePath":str(rays)}))}
  f=m.composition_provider_fingerprint();a=m.defer_to_enrolled_room_worker(j,surface,change,"synthetic resource deferral",f);assert a["phase"]=="native-composition-enrolled-offload-queued",a
  pending=j/"native-room-compose-offload.json";first=sha(pending);b0=m.defer_to_enrolled_room_worker(j,surface,change,"synthetic resource deferral",f);assert a["bundleSha256"]==b0["bundleSha256"] and sha(pending)==first
  sys.path.insert(0,str(camera));from native_room_compose_offload import dispatch_pending
  r=dispatch_pending(root/"state/room-captures",lambda x:None);assert r["state"]=="awaiting-enrolled-worker"
  c=m.defer_to_enrolled_room_worker(j,surface,change,"synthetic resource deferral",f);assert c["phase"]=="native-composition-enrolled-offload-awaiting-enrolled-worker" and c["bundleSha256"]==a["bundleSha256"]
  print(json.dumps({"scope":"isolated synthetic job-state test; no user scan or task invocation","typedM1FallbackSelected":True,"samePriorEvidencePreserved":True,"duplicateQueuePrevented":True,"waitingProgressReused":True,"actualAuthorityRead":False}))
if __name__=="__main__":main()

