"""Existing whole-room candidate -> content-addressed native COLMAP MVS job.
No map publication. Native geometrically consistent filtered PatchMatch only.
"""
import argparse,hashlib,json,os,sys,time,subprocess
from pathlib import Path
from joint_alignment import images
from joint_incremental import sha,model_files,read,put
P=Path(__file__).resolve().parent;H=P.parents[1]
sys.path.insert(0,str(H/'src/housebot/runtime'))
from perception_scheduler import exclusive_resource,capacity_decision
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def candidate_models(target):
 if (target/'sparse/images.bin').is_file() and (target/'joint-to-original-sim3.json').is_file():yield target/'sparse',target/'joint-to-original-sim3.json'
 else:
  progress=target/'progress.json'
  if progress.is_file():
   d=read(progress)
   if d.get('phase')!='candidate-complete-awaiting-independent-comparison':return
   for q in d.get('modelPaths',[]):
    m=(target/q).resolve();a=m/'joint-to-original-sim3.json'
    if m.is_relative_to(target.resolve()) and a.is_file():yield m,a
def plan(target,exe,transform,hold_ids=None):
 target=target.resolve();jobroot=target/'native-dense-candidates';jobroot.mkdir(exist_ok=True)
 partition=jobroot/'holdout-ids.json'
 if hold_ids is not None:
  if partition.is_file():assert read(partition)['imageIds']==list(hold_ids)
  else:put(partition,{'imageIds':list(hold_ids),'source':'existing independently evaluated scan split'})
 elif partition.is_file():hold_ids=read(partition)['imageIds']
 for m,alignment in candidate_models(target):
  old=read(alignment);assert old.get('all',{}).get('n',0)>=8 and old.get('scale',0)>0
  sparse=model_files(m);frame=hashlib.sha256(canonical(sparse)).hexdigest();im=images(m)
  if len(im)<8:continue
  ids=set(map(int,hold_ids)) if hold_ids is not None else {v[0] for k,v in im.items() if int(hashlib.sha256(k.encode()).hexdigest()[:8],16)%10==0}
  if not ids:ids={min(v[0] for v in im.values())}
  if not ids.issubset({v[0] for v in im.values()}) or len(im)-len(ids)<3:raise ValueError('Invalid existing heldout partition')
  base={'schema':1,'producer':'COLMAP 4.2.1 CUDA PatchMatchStereo','nativeExeSha256':sha(exe),'candidateFrameSha256':frame,'sparseSha256':sparse,'mapFrameSha256':sha(transform),'alignmentSha256':sha(alignment),'holdoutImageIds':sorted(ids),'maxImageSize':1024,'maxSourceImages':12,'geometricConsistency':True,'filter':True,'cacheSizeGB':1}
  prekey=hashlib.sha256(canonical(base)).hexdigest();index=jobroot/f'{prekey}.json'
  if index.is_file():
   entry=read(index);job=jobroot/entry['jobId'];manifest=read(job/'job.json')
   if manifest['identity']==base:
    # Cheap repeated stat audit; actual SHA rechecked before compute.
    unchanged=all((target/'images'/q['name']).is_file() and (target/'images'/q['name']).stat().st_size==q['bytes'] and (target/'images'/q['name']).stat().st_mtime_ns==q['mtimeNs'] for q in manifest['imageEvidence'])
    if unchanged:yield job;continue
  evidence=[];image_root=(target/'images').resolve()
  for name,v in sorted(im.items()):
   file=(image_root/name).resolve();assert file.is_relative_to(image_root) and file.is_file()
   st=file.stat();evidence.append({'name':name,'id':v[0],'role':'heldout' if v[0] in ids else 'train','sha256':sha(file),'bytes':st.st_size,'mtimeNs':st.st_mtime_ns})
  key=hashlib.sha256(canonical({'identity':base,'imageEvidence':[{k:v for k,v in q.items() if k!='mtimeNs'} for q in evidence]})).hexdigest();job=jobroot/key;job.mkdir(exist_ok=True)
  if not (job/'job.json').is_file():put(job/'job.json',{'jobId':key,'identity':base,'candidateModel':str(m.relative_to(target)),'alignment':str(alignment.relative_to(target)),'imageEvidence':evidence,'mapModified':False,'authority':'candidate-only','captureTime':None,'units':'unscaled COLMAP reconstruction units'})
  if not (job/'status.json').is_file():put(job/'status.json',{'phase':'queued-awaiting-native-resource-profile','updated':time.time(),'mapModified':False})
  put(index,{'jobId':key});yield job
def stage(exe,job,label,args):
 put(job/'status.json',{'phase':label,'updated':time.time(),'mapModified':False})
 with (job/f'{label}.log').open('w') as log:
  r=subprocess.run([str(exe),*map(str,args)],cwd=exe.parent,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
 if r.returncode:raise RuntimeError(f'{label}: native exit {r.returncode}')
def run(job,exe,transform):
 from perception_health import gpu,memory
 target=job.parents[1];m=read(job/'job.json');identity=m['identity'];profile=H/'state/room-captures/native-dense-resource-profile.json'
 if not profile.is_file():return 'queued-awaiting-native-resource-profile'
 profile=read(profile)
 if profile.get('nativeExeSha256')!=identity['nativeExeSha256'] or profile.get('maxImageSize')!=identity['maxImageSize'] or profile.get('sourceImages')!=identity['maxSourceImages'] or profile.get('queueCacheSizeGB')!=identity['cacheSizeGB'] or profile.get('profiledCacheSizeGB',0)<identity['cacheSizeGB']:return 'queued-awaiting-matching-resource-profile'
 with exclusive_resource(H/'state/runtime-leases/box-gpu-heavy.lock') as held:
  if not held:return 'defer_gpu_lease'
  state=capacity_decision({'ram':memory(),'gpu':gpu()},ram_mib=profile['ramMiB'],gpu_mib=profile['gpuMiB'])
  if state!='ready':return state
  if read(job/'status.json')['phase']=='complete':return 'complete'
  try:
   assert sha(exe)==identity['nativeExeSha256'] and sha(transform)==identity['mapFrameSha256'] and model_files(target/m['candidateModel'])==identity['sparseSha256'] and sha(target/m['alignment'])==identity['alignmentSha256']
   train=[]
   for q in m['imageEvidence']:
    f=target/'images'/q['name'];assert sha(f)==q['sha256']
    if q['role']=='train':train.append(q['name'])
   # Native Windows runtime is not reliably long-path aware (actual UCRT crash
   # above MAX_PATH). Use a short content-addressed processing directory only.
   processing=H/'state/reconstruction/colmap'/('dense-'+m['jobId'][:16]);processing.mkdir(exist_ok=False)
   put(processing/'job-reference.json',{'jobId':m['jobId'],'jobPath':str(job),'candidateFrameSha256':identity['candidateFrameSha256']})
   workspace=processing/'workspace'
   (processing/'training-images.txt').write_text('\n'.join(train)+'\n',encoding='utf-8')
   (processing/'heldout-ids.txt').write_text('\n'.join(map(str,identity['holdoutImageIds']))+'\n',encoding='utf-8')
   training_model=processing/'training-model';training_model.mkdir()
   stage(exe,job,'native-remove-holdouts',['image_deleter','--input_path',target/m['candidateModel'],'--output_path',training_model,'--image_ids_path',processing/'heldout-ids.txt'])
   if set(images(training_model))!=set(train):raise ValueError('Native training model partition mismatch')
   stage(exe,job,'native-undistortion',['image_undistorter','--image_path',target/'images','--input_path',training_model,'--output_path',workspace,'--image_list_path',processing/'training-images.txt','--max_image_size',identity['maxImageSize'],'--num_patch_match_src_images',identity['maxSourceImages'],'--num_threads',2])
   cfg=(workspace/'stereo/patch-match.cfg').read_text().splitlines()
   if len(cfg)%2 or any(x not in train for x in cfg[::2]) or set(images(workspace/'sparse'))!=set(train):raise ValueError('Native workspace includes heldout or missing training images')
   # Native automatic sources draw only from the proven training-only sparse model.
   for src in cfg[1::2]:
    if src.startswith('__auto__'):continue
    if any(x.strip() not in train for x in src.split(',') if x.strip()):raise ValueError('Native config includes heldout source')
   stage(exe,job,'native-geometric-patchmatch',['patch_match_stereo','--workspace_path',workspace,'--PatchMatchStereo.max_image_size',identity['maxImageSize'],'--PatchMatchStereo.geom_consistency',1,'--PatchMatchStereo.filter',1,'--PatchMatchStereo.cache_size',identity['cacheSizeGB'],'--PatchMatchStereo.gpu_index',0])
   files=[{'name':str(q.relative_to(workspace)),'sha256':sha(q),'bytes':q.stat().st_size} for q in sorted((workspace/'stereo/depth_maps').rglob('*.geometric.bin'))]
   if not files:raise ValueError('No geometric native depth output')
   put(job/'status.json',{'phase':'complete','updated':time.time(),'mapModified':False,'workspacePath':str(workspace.relative_to(H)),'nativeDepthMaps':files,'workspaceSparseSha256':model_files(workspace/'sparse')})
   return 'complete'
  except Exception as ex:
   put(job/'status.json',{'phase':'incomplete','updated':time.time(),'mapModified':False,'error':str(ex)});return 'incomplete'
def main():
 a=argparse.ArgumentParser();a.add_argument('--candidate',type=Path,required=True);a.add_argument('--colmap',type=Path,required=True);a.add_argument('--transform',type=Path,required=True);a.add_argument('--holdout-ids',nargs='*',type=int);a.add_argument('--run',action='store_true');v=a.parse_args()
 for job in plan(v.candidate,v.colmap,v.transform,v.holdout_ids):
  phase=run(job,v.colmap,v.transform) if v.run else read(job/'status.json')['phase']
  if v.run and phase=='complete':
   # Native GPU lease has been released. Convert calibrated geometry on CPU
   # without occupying GPU while downstream standard occupancy/surface workers wait.
   status=read(job/'status.json');spec=read(job/'job.json');out=job/'calibrated-depth';native_receipt=job/'native-depth-receipt.json'
   if not native_receipt.is_file():put(native_receipt,status)
   if not (out/'plane-sweep-receipt.json').is_file():
    with (job/'native-depth-export.log').open('w') as log:
     proc=subprocess.run([sys.executable,'-B',str(P/'export_native_dense_depth.py'),'--workspace',str(H/status['workspacePath']),'--source-model',str(v.candidate/spec['candidateModel']),'--job',str(job/'job.json'),'--depth-records',str(native_receipt),'--out',str(out)],stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
    phase='calibrated-depth-ready' if proc.returncode==0 else 'native-depth-ready-export-incomplete'
   else:phase='calibrated-depth-ready'
   status['phase']=phase;status['updated']=time.time()
   if phase=='calibrated-depth-ready':status['calibratedDepthReceipt']={'path':str((out/'plane-sweep-receipt.json').relative_to(job)),'sha256':sha(out/'plane-sweep-receipt.json')}
   put(job/'status.json',status)
  print(json.dumps({'job':str(job),'phase':phase,'images':len(read(job/'job.json')['imageEvidence'])}))
if __name__=='__main__':main()
