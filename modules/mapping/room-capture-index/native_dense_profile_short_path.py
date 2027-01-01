"""Bounded actual native COLMAP CUDA profile; shared GPU lease, no live map change."""
import json,sys,time,subprocess,hashlib,struct
from pathlib import Path
import psutil,numpy as np
from dense_candidate import P,H,read,put,sha,images,exclusive_resource
from perception_health import gpu,memory
job=Path(sys.argv[1]).resolve();exe=Path(sys.argv[2]).resolve();src=job.parents[1];m=read(job/'job.json');ident=m['identity'];assert sha(exe)==ident['nativeExeSha256']
# Actual contiguous high-resolution capture training subset, explicitly supplied as job evidence.
ids={int(x) for x in sys.argv[3:]};assert len(ids)==13 and ids.isdisjoint(ident['holdoutImageIds'])
selected=[q for q in m['imageEvidence'] if q['id'] in ids and q['role']=='train'];assert len(selected)==13
out=H/'state/reconstruction/colmap'/('dense-profile-'+m['jobId'][:10]);out.mkdir(exist_ok=False);source_model=src/m['candidateModel'];base=out/'sparse';base.mkdir()
for q in selected:assert sha(src/'images'/q['name'])==q['sha256']
(out/'exclude-ids.txt').write_text('\n'.join(str(q['id']) for q in m['imageEvidence'] if q['id'] not in ids)+'\n')
names={q['name'] for q in selected};(out/'include-images.txt').write_text('\n'.join(sorted(names))+'\n')
with exclusive_resource(H/'state/runtime-leases/box-gpu-heavy.lock') as held:
 if not held:put(out/'receipt.json',{'phase':'defer_gpu_lease'});sys.exit(3)
 baseline=gpu();ram0=memory();print('native profile baseline',baseline.get('freeMiB'),ram0.get('availableMiB'),flush=True)
 samples=[];results=[]
 def stage(label,args,timeout):
  start=time.monotonic()
  with (out/f'{label}.log').open('w') as log:
   proc=subprocess.Popen([str(exe),*map(str,args)],cwd=exe.parent,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
   while proc.poll() is None:
    try:r=psutil.Process(proc.pid);rss=r.memory_info().rss+sum(c.memory_info().rss for c in r.children(recursive=True))
    except (psutil.NoSuchProcess,psutil.AccessDenied):rss=0
    g=gpu();mem=memory();samples.append({'stage':label,'rssMiB':rss/2**20,'gpuFreeMiB':g.get('freeMiB'),'ramAvailableMiB':mem.get('availableMiB')})
    if time.monotonic()-start>timeout:proc.terminate();proc.wait(15);raise RuntimeError(f'{label} timeout')
    time.sleep(.5)
  results.append({'stage':label,'seconds':time.monotonic()-start,'returncode':proc.returncode})
  if proc.returncode:raise RuntimeError(f'{label}: native exit {proc.returncode}')
 try:
  stage('remove-other-views',['image_deleter','--input_path',source_model,'--output_path',base,'--image_ids_path',out/'exclude-ids.txt'],30)
  assert set(images(base))==names
  ws=out/'workspace'
  stage('native-undistort',['image_undistorter','--image_path',src/'images','--input_path',base,'--output_path',ws,'--image_list_path',out/'include-images.txt','--max_image_size',1024,'--num_patch_match_src_images',12,'--num_threads',2],60)
  assert set(images(ws/'sparse'))==names
  stage('native-geometric-patchmatch',['patch_match_stereo','--workspace_path',ws,'--PatchMatchStereo.max_image_size',1024,'--PatchMatchStereo.geom_consistency',1,'--PatchMatchStereo.filter',1,'--PatchMatchStereo.cache_size',2,'--PatchMatchStereo.gpu_index',0],240)
  depth=[]
  for p in sorted((ws/'stereo/depth_maps').rglob('*.geometric.bin')):
   with p.open('rb') as f:
    dims=bytearray()
    while dims.count(b'&')<3:
     q=f.read(1)
     if not q:raise ValueError('Native depth header truncated')
     dims.extend(q)
    w,h,c=map(int,dims.decode().strip('&').split('&'));v=np.fromfile(f,np.float32);assert len(v)==w*h*c and c==1
    valid=np.isfinite(v)&(v>0);depth.append({'name':p.name,'sha256':sha(p),'dimensions':[w,h,c],'validPixels':int(valid.sum()),'totalPixels':len(v)})
  assert len(depth)==13 and sum(d['validPixels'] for d in depth)>0
  result={'phase':'complete','sourceJobId':m['jobId'],'nativeExeSha256':ident['nativeExeSha256'],'maxImageSize':1024,'sourceImages':12,'cacheSizeGB':2,'profileImageIds':sorted(ids),'imageEvidence':selected,'initialGpuFreeMiB':baseline.get('freeMiB'),'initialRamAvailableMiB':ram0.get('availableMiB'),'peakWorkerRssMiB':max(q['rssMiB'] for q in samples),'minGpuFreeMiB':min(q['gpuFreeMiB'] for q in samples if q['gpuFreeMiB'] is not None),'minRamAvailableMiB':min(q['ramAvailableMiB'] for q in samples if q['ramAvailableMiB'] is not None),'depthMaps':depth,'stages':results,'samples':samples,'mapModified':False}
  put(out/'receipt.json',result);print(json.dumps({k:v for k,v in result.items() if k not in ('imageEvidence','depthMaps','samples')}),flush=True)
 except Exception as e:
  put(out/'receipt.json',{'phase':'incomplete','stages':results,'samples':samples,'error':str(e),'mapModified':False});raise
