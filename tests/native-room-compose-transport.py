"""Disposable localhost mTLS protocol proof; generated geometry/receipts only.
No production credentials, endpoints, service changes or actual map authority.
"""
import base64,contextlib,hashlib,http.client,json,pathlib,shutil,socket,ssl,subprocess,sys,tempfile,threading,time,zipfile
P=pathlib.Path;ROOT=P(__file__).resolve().parents[1];SRC=ROOT/"modules/sensors/native-camera"
sys.path.insert(0,str(SRC))
from native_room_compose_transport import inspect_archive,digest_file,IDENTITY_KEYS,BOUND_KEYS,PHASE
from native_room_compose_worker import pull_bundle,upload_result

def sha(b):return hashlib.sha256(b).hexdigest()
def encode(x):return json.dumps(x,sort_keys=True).encode()
def zip_bytes(path,files,m):
 m=dict(m);m["files"]=[{"name":n,"sha256":sha(b),"bytes":len(b)} for n,b in files.items()]
 with zipfile.ZipFile(path,"x",compression=zipfile.ZIP_STORED) as z:
  for n,b in files.items():z.writestr(n,b)
  z.writestr("manifest.json",encode(m))
 return m

def main():
 openssl=P("C:/Program Files/Git/usr/bin/openssl.exe")
 if not openssl.is_file():openssl=P("openssl")
 with tempfile.TemporaryDirectory(prefix="hb-native-compose-mtls-") as td:
  root=P(td);cert=root/"tls";cert.mkdir()
  for name in ("server","client"):
   subprocess.run([str(openssl),"req","-x509","-newkey","rsa:2048","-nodes","-keyout",str(cert/(name+".key")),"-out",str(cert/(name+".crt")),"-days","1","-subj","/CN=localhost","-addext","subjectAltName=IP:127.0.0.1"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
  def run_endpoint(bundle,client_action):
   with socket.socket() as sock:sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
   s=(SRC/"automatic_calibration_transport.py.in").read_text()
   original='TLS=Path("__HB_root_platform_slash_79f01eb0b9ccb8__/work/dot-kiosk-archive/archive-tls")'
   assert s.count(original)==1
   s=s.replace(original,"TLS=Path("+repr(str(cert))+")")
   original='Srv_PLACEHOLDER'
   old='srv=Server(("__HB_host_ip_53ae0a396c43b8__",19910),Handler)'
   assert s.count(old)==1;s=s.replace(old,'srv=Server(("127.0.0.1",'+str(port)+'),Handler)')
   ns={"__name__":"disposable_transport","__file__":str(SRC/"automatic_calibration_transport.py.in")}
   exec(compile(s,"disposable_transport","exec"),ns)
   box=[];errors=[]
   def server():
    try:box.append(ns["serve"](bundle,deadline=20))
    except BaseException as e:errors.append(e)
   t=threading.Thread(target=server,daemon=True);t.start()
   def conn():
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(str(cert/"server.crt"));ctx.load_cert_chain(str(cert/"client.crt"),str(cert/"client.key"))
    serverpin=sha(ssl.PEM_cert_to_DER_cert((cert/"server.crt").read_text()))
    c=http.client.HTTPSConnection("127.0.0.1",port,context=ctx,timeout=10)
    c.connect();assert sha(c.sock.getpeercert(binary_form=True))==serverpin;return c
   for _ in range(100):
    try:
     c=conn();c.request("GET","/v1/calibration/ready");response=c.getresponse();ready=json.loads(response.read());c.close();assert response.status==200;break
    except (ConnectionError,OSError,ssl.SSLError):time.sleep(.05)
   else:raise RuntimeError("disposable endpoint did not start")
   client_result=client_action(conn,ready)
   t.join(25);assert not t.is_alive() and not errors and box and box[0]
   return client_result,box[0]
  # Existing camera retrieve/pair wire shape unchanged (synthetic camera metadata).
  for phase in ("retrieve","pair"):
   job="1"*32 if phase=="retrieve" else "2"*32;frame=sha(b"camera-frame");mapframe=sha(b"camera-map")
   m={"jobId":job,"phase":phase,"sourceId":"test-camera","frameSha256":frame,"mapFrameSha256":mapframe,"referenceSha256":sha(b"ref"),"depthSha256":sha(b"depth"),"scanView":1}
   bundle=root/(phase+".zip")
   with zipfile.ZipFile(bundle,"x") as z:z.writestr("manifest.json",encode(m));z.writestr("query-bundle.zip",b"neutral fixture")
   def camera(conn,ready):
    assert set(ready)=={"jobId","phase","bundleSha256"}
    c=conn();c.request("GET",f"/v1/calibration/{job}/bundle");r=c.getresponse();assert r.status==200 and sha(r.read())==ready["bundleSha256"];c.close()
    result={"results":[{"sourceId":"test-camera","frameSha256":frame,"rankedDepthSupportedReferences":[{"scanView":1}]}],"mapFrameSha256":mapframe} if phase=="retrieve" else {k:m[k] for k in ("sourceId","frameSha256","mapFrameSha256","referenceSha256","depthSha256","scanView")}
    if phase=="pair":result["worldGeometryEligible"]=False
    packet={"jobId":job,"phase":phase,"sourceId":"test-camera","bundleSha256":ready["bundleSha256"],"result":result}
    c=conn();c.request("POST",f"/v1/calibration/{job}/result",encode(packet),{"Content-Type":"application/json"});r=c.getresponse();assert r.status==200 and json.loads(r.read())["accepted"];c.close()
    return packet
   a,b=run_endpoint(bundle,camera);assert a==b
  # Native envelope > old 5 MiB camera input and >64 KiB result limits.
  job="3"*32;frame=sha(b"neutral-map-frame");depth=sha(b"neutral-depth-receipt");native=sha(b"synthetic-native-executable-identifier")
  j=encode({"identity":{"candidateFrameSha256":frame}});oldmesh=b"neutral historical geometry";currentmesh=b"neutral current geometry"
  oldframe=encode({"matrix_column_vector":[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]});curframe=oldframe
  oldreceipt=encode({"kind":"native-khronos-current-historical-composition-candidate","scope":"synthetic transport only"})
  prior=encode({"isAuthoritative":True,"captureFinishedUnixMs":1,"canonicalAssets":[{"name":"composed-native-candidate.ply","sha256":sha(oldmesh)}],"frameTransform":{"sha256":sha(oldframe)},"sourceCompositionReceipt":{"sha256":sha(oldreceipt)}})
  surface=encode({"artifacts":[{"name":"mesh.ply","sha256":sha(currentmesh)}],"evidence":{"candidateFrameSha256":frame,"depthReceiptSha256":depth}})
  geometry=bytes(6*1024*1024);frames=b"synthetic native geometry frame\n";ray=encode({"sourceJobSha256":sha(j),"sourceDepthReceiptSha256":depth,"candidateFrameSha256":frame,"framesFileSha256":sha(frames),"views":[{"geometryFile":"frame.bin","geometrySha256":sha(geometry),"validRays":len(geometry)//12}]})
  files={"historical/mesh.ply":oldmesh,"historical/status.json":prior,"historical/normal-to-station-transform.json":oldframe,"historical/source-composition-receipt.json":oldreceipt,"current/mesh.ply":currentmesh,"current/receipt.json":surface,"current/job.json":j,"current/joint-to-station-transform.json":curframe,"rays/receipt.json":ray,"rays/frames.tsv":frames,"rays/frame.bin":geometry}
  m={"jobId":job,"phase":PHASE,"profile":"M36","sourceJobSha256":sha(j),"sourceDepthReceiptSha256":depth,"candidateFrameSha256":frame,"currentSurfaceReceiptSha256":sha(surface),"priorMapSha256":sha(prior),"nativeExecutableSha256":native,"rayInputReceiptSha256":sha(ray),"frameTransformSha256":sha(curframe),"historicalMeshSha256":sha(oldmesh),"historicalTransformSha256":sha(oldframe),"historicalSourceKind":"accepted-current-map","priorUpperNs":1000000}
  bundle=root/"native-compose.zip";m=zip_bytes(bundle,files,m);assert bundle.stat().st_size>5*1024*1024;inspect_archive(bundle)
  prep=encode({"scope":"generated transport test only"});file={"product/composed-native-candidate.ply":b"synthetic-output"*10000,"product/historical-unobserved-retained.ply":b"synthetic historical retained","product/historical-vertex-native-states.tsv":b"synthetic\n","product/native.log":b"synthetic TRANSPORT fixture, not native execution","historical-preparation/receipt.json":prep}
  rec={"kind":"native-khronos-current-historical-composition-candidate","isAuthoritative":False,"mapModified":False,"identity":{"profile":"M36","candidateFrameSha256":frame,"nativeMeshExecutableSha256":native,"meshInputSha256":sha(prep)},"input":{"currentNativeDepthSha256":depth,"currentNativeSurfaceReceiptSha256":sha(surface),"oldStatusSha256":sha(prior),"currentRayInputReceiptSha256":sha(ray),"jointToStationSha256":sha(curframe),"oldMeshSha256":sha(oldmesh),"oldNormalToStationSha256":sha(oldframe),"oldPriorObservationUpperBoundNs":1000000},"artifacts":[{"name":n.split("/",1)[1],"sha256":sha(b),"bytes":len(b)} for n,b in file.items() if n.startswith("product/")]}
  file["product/receipt.json"]=encode(rec);out=root/"synthetic-result.zip";rm={k:m[k] for k in ("jobId","phase","profile",*IDENTITY_KEYS,*BOUND_KEYS)};rm["bundleSha256"]=digest_file(bundle);zip_bytes(out,file,rm);assert out.stat().st_size>65536
  def room(conn,ready):
   assert ready["bundleBytes"]==bundle.stat().st_size
   pulled,m2=pull_bundle(conn,ready,root/"client");assert digest_file(pulled)==digest_file(bundle)
   # Wrong declared digest is rejected without accepting/storing the result.
   c=conn();tag="sha-256=:"+base64.b64encode(bytes(32)).decode()+":"
   with out.open("rb") as f:c.request("POST",f"/v1/calibration/{job}/result",f,{"Content-Type":"application/zip","Content-Length":str(out.stat().st_size),"Content-Digest":tag});r=c.getresponse();assert r.status==400;r.read();c.close()
   return upload_result(conn,m2,pulled,out)
  a,b=run_endpoint(bundle,room);assert a["archiveSha256"]==b["result"]["archiveSha256"]==digest_file(out)
  assert digest_file(P(b["result"]["archive"]))==digest_file(out)
  # Native Hydra typed branch: generated depth raster and synthetic graph only.
  from native_hydra_job import inspect_archive as inspect_hydra,canonical as hc
  hyjob="4"*32;hyframe=sha(b"neutral Hydra frame");hydepth=sha(b"neutral depth")
  hytiming=sha(b"neutral timing");hycapture=sha(b"neutral capture manifest");hysession="neutral-session"
  hj=encode({"identity":{"candidateFrameSha256":hyframe,"captureSession":hysession}})
  hyident={"sourceJobSha256":sha(hj),"sourceDepthReceiptSha256":hydepth,"sourceTimingReceiptSha256":hytiming,"candidateFrameSha256":hyframe,"sourceCaptureManifestSha256":hycapture,"captureSession":hysession,"scope":"synthetic exact depth only"}
  hyframes=b"neutral calibrated timeline";raster=bytes(16)
  dm={"identity":hyident,"framesSha256":sha(hyframes),"views":[{"imageId":1,"rasterFile":"1.depth.f32le","rasterSha256":sha(raster),"width":2,"height":2,"validPixels":4}]}
  depthzip=root/"hydra-depth.zip"
  with zipfile.ZipFile(depthzip,"x") as z:z.writestr("manifest.json",json.dumps(dm,separators=(",",":")));z.writestr("frames.tsv",hyframes);z.writestr("1.depth.f32le",raster)
  hexe=sha(b"neutral native Hydra exe");hsrc=sha(b"neutral source");hbuild=sha(b"neutral build")
  hm={"jobId":hyjob,"phase":"native-hydra",**{k:v for k,v in hyident.items() if k!="scope"},"sourceArchiveSha256":digest_file(depthzip),"sourceManifestSha256":sha(json.dumps(dm).encode()),"nativeExecutableSha256":hexe,"nativeSourceSha256":hsrc,"nativeBuildSha256":hbuild}
  hb=root/"hydra-typed-input.zip";hm=zip_bytes(hb,{"input/hydra-depth-only-input.zip":depthzip.read_bytes(),"input/job.json":hj},hm);inspect_hydra(hb)
  basis={**hyident,"sourceArchiveSha256":hm["sourceArchiveSha256"],"sourceManifestSha256":hm["sourceManifestSha256"],"nativeExeSha256":hexe,"nativeSourceSha256":hsrc,"nativeBuildSha256":hbuild}
  graph=encode({"nodes":[{"id":"p","layer":3},{"id":"r","layer":4}],"edges":[{"source":"p","target":"r"}]});log=b"synthetic transport graph only"
  hr={"kind":"candidate-native-hydra-room-place-geometry","candidateKey":sha(hc(basis)),"identity":basis,"candidateFrameSha256":hyframe,"captureSession":hysession,"metric":False,"isAuthoritative":False,"mapModified":False,"semanticLabels":False,"rooms":1,"places":1,"edges":1,"artifacts":[{"name":"native-dsg.json","sha256":sha(graph)},{"name":"native-log.txt","sha256":sha(log)}]}
  inner=root/"hydra-synthetic-result.zip"
  with zipfile.ZipFile(inner,"x") as z:z.writestr("receipt.json",encode(hr));z.writestr("native-dsg.json",graph);z.writestr("native-log.txt",log)
  hresult=root/"hydra-typed-result.zip";hres={k:v for k,v in hm.items() if k!="files"};hres["bundleSha256"]=digest_file(hb);zip_bytes(hresult,{"output/hydra-result.zip":inner.read_bytes()},hres)
  def hydra(conn,ready):
   bundle,hm2=pull_bundle(conn,ready,root/"client-hydra")
   assert digest_file(bundle)==digest_file(hb)
   return upload_result(conn,hm2,bundle,hresult)
  ha,hbret=run_endpoint(hb,hydra);assert ha["archiveSha256"]==hbret["result"]["archiveSha256"]==digest_file(hresult)
  # Neutral registration wire fixture. This verifies the transport/schema,
  # not native GTSAM accuracy. No retained home data or actual invocation.
  import native_registration_graph_job as reg
  from native_registration_graph_job import canonical,identity_from_factors
  ident4=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];cov=[[1,0],[0,1]]
  landmark=sha(b'neutral-landmarks');display=sha(b'neutral-display')
  obs=lambda i,hold:{'landmarkId':i,'xyz':[1,2,3],'originalUv':[1,2],'tangentFocalPixels':[1,2],'validLensRay':True,'heldout':hold,'usedInRefinement':not hold,'originalResidualFocalPx':[0,0],'originalOutcome':'neutral-fixture'}
  frame={'source':'neutral','registrationSha256':sha(b'neutral-registration'),'registrationQualitySha256':sha(b'neutral-quality'),'registrationGeneration':'fixture-gen','frameSha256':sha(b'neutral-frame'),'frameObservedAt':'fixture','lensEpoch':'fixture-lens','focalPx':1,'worldFromCamera':ident4,'sourceLandmarkIndexSha256':landmark,'referenceDisplayTransformSha256':display,'conditionalTrainingResidualCovariancePx2':cov,'residualReproductionMaxPx':0,'trainingRows':1,'heldoutRows':1,'heldoutSupportThresholdPx':2,'observations':[obs(1,False),obs(5,True)]}
  e={'schema':1,'kind':'exact-existing-camera-registration-factor-evidence','referenceFrame':'colmap-landmark-index:'+landmark,'landmarkIndexSha256':landmark,'referenceDisplayTransformSha256':display,'metric':False,'units':'fixture','captureTime':None,'frames':[frame]}
  identity=identity_from_factors(e);prepared=root/'neutral-registration';prepared.mkdir();es=canonical(e);(prepared/'source-factors.json').write_bytes(es)
  job={'jobKey':sha(canonical(identity)),'identity':identity,'sourceEvidenceSha256':sha(es),'sourceEvidenceFile':'source-factors.json'};(prepared/'job.json').write_bytes(canonical(job));rin=reg.package(prepared,root/'registration-requests');rm=reg.inspect_archive(rin)
  rf={'source':'neutral','sourceRegistrationSha256':frame['registrationSha256'],'sourceRegistrationQualitySha256':frame['registrationQualitySha256'],'sourceRegistrationGeneration':frame['registrationGeneration'],'sourceFrameSha256':frame['frameSha256'],'lensEpoch':frame['lensEpoch'],'candidateWorldFromCamera':ident4,'conditionalTrainingResidualCovariancePx2':cov,'conditionalLinearizedPoseCovariance':None,'trainingFactors':1,'heldoutFactorsExcluded':1}
  receipt={'kind':'native-fixed-reference-registration-candidate','sourceEvidenceSha256':sha(es),'nativeSourceSha256':reg.PROVIDER_SHA,'referenceFrame':e['referenceFrame'],'landmarkIndexSha256':landmark,'referenceDisplayTransformSha256':display,'isAuthoritative':False,'mapModified':False,'metric':False,'heldoutNeverUsed':True,'betweenPoseFactors':0,'nativeIncrementalFrames':1,'fixedAnchors':1,'sharedTrainingLandmarks':1,'frames':[rf]}
  reg.validate_receipt(receipt,rm,e);rout=root/'registration-typed-result.zip';result_m={k:rm[k] for k in reg.IDENTITY_KEYS};result_m['bundleSha256']=digest_file(rin);zip_bytes(rout,{'receipt.json':canonical(receipt)},result_m);reg.inspect_archive(rout,rm,result=True)
  def registration(conn,ready):
   bundle,mr=pull_bundle(conn,ready,root/"client-registration");assert digest_file(bundle)==digest_file(rin)
   return upload_result(conn,mr,bundle,rout)
  ra,rb=run_endpoint(rin,registration);assert ra["archiveSha256"]==rb["result"]["archiveSha256"]==digest_file(rout)
  from native_enrolled_transport import codec
  try:codec("arbitrary-command")
  except ValueError:pass
  else:raise AssertionError("unlisted phase admitted")
  print(json.dumps({"cameraRetrieve":True,"cameraPair":True,"nativeTypedInputBytes":bundle.stat().st_size,"nativeTypedReturnBytes":out.stat().st_size,"mTLSClientPin":True,"badDeclaredDigestRejected":True,"exactArtifactRoundtrip":True,"hydraTypedRoundtrip":True,"registrationTypedRoundtrip":True,"unknownPhaseRejected":True,"scope":"synthetic transport fixture only; actual native M1 algorithm already tested separately"}))
if __name__=="__main__":main()

