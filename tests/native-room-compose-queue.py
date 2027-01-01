"""Disposable synthetic native offload queue/idempotent candidate-import proof.
No actual map mutation or network service.
"""
import hashlib,json,pathlib,sys,tempfile,zipfile
P=pathlib.Path;ROOT=P(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"modules/sensors/native-camera"))
from native_room_compose_offload import enqueue_completed_scan,dispatch_pending
from native_room_compose_transport import inspect_archive,digest_file,IDENTITY_KEYS,BOUND_KEYS
def sha(b):return hashlib.sha256(b).hexdigest()
def jsonfile(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,sort_keys=True));return p
def main():
 with tempfile.TemporaryDirectory(prefix="hb-compose-queue-fixture-") as t:
  root=P(t);base=root/"captures/session/reconstruction/joint-new";job=base/"native-dense-candidates/strict";job.mkdir(parents=True)
  frame=sha(b"neutral-map");depth=sha(b"neutral-depth");exe=sha(b"neutral-fixed-native-exe")
  jp=jsonfile(job/"job.json",{"identity":{"candidateFrameSha256":frame,"captureCreatedUnixMs":20}})
  old=root/"old";old.mkdir();(old/"surface.ply").write_bytes(b"neutral-old-geometry");oldframe=jsonfile(old/"frame.json",{"matrix_column_vector":[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]});oldrec=jsonfile(old/"composition-receipt.json",{"scope":"synthetic old composition fixture"})
  prior=jsonfile(old/"current.json",{"isAuthoritative":True,"captureFinishedUnixMs":10,"canonicalAssets":[{"name":"composed-native-candidate.ply","path":str(old/"surface.ply"),"sha256":digest_file(old/"surface.ply")}],"frameTransform":{"path":str(oldframe),"sha256":digest_file(oldframe)},"sourceCompositionReceipt":{"path":str(oldrec),"sha256":digest_file(oldrec)}})
  cur=job/"surface";cur.mkdir();(cur/"mesh.ply").write_bytes(b"neutral current geometry");surface=jsonfile(cur/"receipt.json",{"evidence":{"candidateFrameSha256":frame,"depthReceiptSha256":depth},"artifacts":[{"name":"mesh.ply","sha256":digest_file(cur/"mesh.ply")}]})
  currentframe=jsonfile(job/"frame.json",{"matrix_column_vector":[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]})
  rays=job/"rays";rays.mkdir();(rays/"frame.bin").write_bytes(bytes(12));(rays/"frames.tsv").write_text("synthetic geometry frame\n")
  jsonfile(rays/"receipt.json",{"sourceJobSha256":digest_file(jp),"sourceDepthReceiptSha256":depth,"candidateFrameSha256":frame,"framesFileSha256":digest_file(rays/"frames.tsv"),"views":[{"geometryFile":"frame.bin","geometrySha256":digest_file(rays/"frame.bin"),"validRays":1}]})
  args=dict(job=jp,surface_receipt=surface,prepared_rays=rays,frame_transform=currentframe,prior_manifest=prior,native_executable_sha256=exe)
  q=enqueue_completed_scan(**args);assert enqueue_completed_scan(**args)==q
  seen=[]
  def timeout(bundle):seen.append(digest_file(bundle));return None
  wait=dispatch_pending(root/"captures",timeout);assert wait["state"]=="awaiting-enrolled-worker"
  def complete(bundle):
   seen.append(digest_file(bundle));m=inspect_archive(bundle);prep=b'{"scope":"synthetic preparation"}'
   f={"product/composed-native-candidate.ply":b"synthetic composed geometry","product/historical-unobserved-retained.ply":b"synthetic retained","product/historical-vertex-native-states.tsv":b"synthetic state","product/native.log":b"synthetic transport only","historical-preparation/receipt.json":prep}
   rec={"kind":"native-khronos-current-historical-composition-candidate","candidateKey":sha(b"neutral candidate"),"isAuthoritative":False,"mapModified":False,"identity":{"profile":"M36","candidateFrameSha256":frame,"nativeMeshExecutableSha256":exe,"meshInputSha256":sha(prep)},"input":{"currentNativeDepthSha256":depth,"currentNativeSurfaceReceiptSha256":digest_file(surface),"oldStatusSha256":digest_file(prior),"currentRayInputReceiptSha256":digest_file(rays/"receipt.json"),"jointToStationSha256":digest_file(currentframe),"oldMeshSha256":m["historicalMeshSha256"],"oldNormalToStationSha256":m["historicalTransformSha256"],"oldPriorObservationUpperBoundNs":m["priorUpperNs"]},"artifacts":[{"name":n.split("/",1)[1],"sha256":sha(b),"bytes":len(b)} for n,b in f.items() if n.startswith("product/")]}
   f["product/receipt.json"]=json.dumps(rec).encode();manifest={k:m[k] for k in ("jobId","phase","profile",*IDENTITY_KEYS,*BOUND_KEYS)};manifest.update(bundleSha256=digest_file(bundle),files=[{"name":n,"sha256":sha(b),"bytes":len(b)} for n,b in f.items()])
   result=bundle.with_suffix(".native-room-compose-result.zip")
   with zipfile.ZipFile(result,"x") as z:
    for n,b in f.items():z.writestr(n,b)
    z.writestr("manifest.json",json.dumps(manifest))
   return {"result":{"state":"native-room-compose-candidate-ready","archive":str(result),"archiveSha256":digest_file(result),"archiveBytes":result.stat().st_size}}
  imported=dispatch_pending(root/"captures",complete);assert imported["state"]=="native-composition-candidate-ready";assert seen[0]==seen[1]==q["bundleSha256"];assert P(imported["receipt"]).is_file()
  assert dispatch_pending(root/"captures",complete) is None
  assert json.loads(prior.read_text())["isAuthoritative"] and not json.loads(P(imported["receipt"]).read_text())["mapModified"]
  print(json.dumps({"queuedStableIdentity":True,"sameBundleAfterTimeout":True,"completedCandidateImported":True,"duplicateNotDispatched":True,"authorityUnchanged":True,"scope":"synthetic queue fixture only"}))
if __name__=="__main__":main()

