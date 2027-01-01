"""Isolated future native Hydra watcher queue proof; no user scan or native result fabricated."""
import pathlib,tempfile,json,hashlib,sys,shutil,zipfile,struct
P=pathlib.Path;SOURCE=P(__file__).resolve().parents[1]
sys.path.insert(0,str(SOURCE/'src/housebot/runtime'))
sys.path.insert(0,str(SOURCE/'modules/mapping/room-capture-index'))
import current_mapping_pipeline as m
h=lambda v:hashlib.sha256(v).hexdigest()
def js(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,sort_keys=True));return p
def main():
 with tempfile.TemporaryDirectory(prefix='hb-hydra-queue-isolated-') as td:
  root=P(td);m.H=root;camera=root/'research/native-camera-stage';camera.mkdir(parents=True)
  for n in ('native_room_compose_transport.py','native_hydra_job.py'):shutil.copyfile(SOURCE/'modules/sensors/native-camera'/n,camera/n)
  cfg=dict(kind='existing-enrolled-calibration-worker',enabled=True,nativeExecutableSha256=h(b'neutral-exe'),nativeSourceSha256=h(b'neutral-source'),nativeBuildSha256=h(b'neutral-build'))
  js(root/'state/calibration/native-hydra-offload-provider.json',cfg)
  j=root/'state/room-captures/neutral/reconstruction/joint-new/native-dense-candidates/new';j.mkdir(parents=True)
  frame=h(b'neutral-map');jp=js(j/'job.json',{'identity':{'candidateFrameSha256':frame,'captureSession':'neutral'}})
  dr=js(j/'calibrated-depth/plane-sweep-receipt.json',{'scope':'neutral fixture only'})
  i={'sourceJobSha256':h(jp.read_bytes()),'sourceDepthReceiptSha256':h(dr.read_bytes()),'sourceTimingReceiptSha256':h(b'neutral-timeline'),'candidateFrameSha256':frame,'sourceCaptureManifestSha256':h(b'neutral-manifest'),'captureSession':'neutral'}
  raster=struct.pack('<f',1.5);frames=b'1 1.depth.f32le 1 1 1 1 0 0 1 2 0 0 0 1 0 0 0\n';d={'identity':i,'framesSha256':h(frames),'views':[{'imageId':1,'rasterFile':'1.depth.f32le','rasterSha256':h(raster),'width':1,'height':1,'validPixels':1}]}
  calls=[]
  def fixture_prepare(argv,log):
   calls.append(argv);script=P(argv[2]).name
   if script=='run_job_change.py':assert '--prepare-only' in argv and '--job' in argv
   elif script=='prepare_depth_only.py':
    path=P(argv[argv.index('--out')+1]);assert not path.exists()
    with zipfile.ZipFile(path,'x') as z:z.writestr('manifest.json',json.dumps(d));z.writestr('frames.tsv',frames);z.writestr('1.depth.f32le',raster)
   else:raise AssertionError(script)
  m.native_step=fixture_prepare
  a=m.ensure_native_hydra(j);assert a['state']=='queued' and a['phase']=='native-hydra-enrolled-queued',a
  p=j/'native-hydra-offload.json';first=h(p.read_bytes());b=m.ensure_native_hydra(j);assert b['bundleSha256']==a['bundleSha256'] and h(p.read_bytes())==first and len(calls)==2
  from native_hydra_job import dispatch_pending
  r=dispatch_pending(root/'state',lambda x:None);assert r['state']=='awaiting-enrolled-worker'
  c=m.ensure_native_hydra(j);assert c['state']=='awaiting-enrolled-worker' and c['bundleSha256']==a['bundleSha256'] and len(calls)==2
  print(json.dumps({'scope':'isolated neutral downstream queue test; fixture preparation only; no actual scan/native result/task invocation','futurePreparationCalls':[P(x[2]).name for x in calls],'typedM1Selected':True,'duplicatePrevented':True,'waitingProgressReused':True,'actualAuthorityRead':False}))
if __name__=='__main__':main()
