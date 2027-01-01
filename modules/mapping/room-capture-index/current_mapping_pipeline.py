"""Automatic current-scan geometry/occupancy on the existing registered map frame.
The latest saved phone capture is an observation epoch, not a replacement for
historical coverage. This module reuses COLMAP native MVS, native Voxblox and
native OctoMap. No estimator, new world store, or automatic authoritative merge.
"""
import argparse,hashlib,json,os,subprocess,sys,time
from pathlib import Path
from dense_candidate import P,H,canonical,run as run_dense
from joint_incremental import read,put,sha
from perception_scheduler import exclusive_resource,capacity_decision

def plan_current(candidate,source_job,root):
 candidate=candidate.resolve();source=read(source_job/'job.json');fixed=set(source['identity']['holdoutImageIds'])
 # New automated candidate names were namespaced from verified saved-capture receipts.
 # Legacy manual candidate is recognized by exact existing strict job provenance,
 # not guessed from filename or by regenerating an identical heavy job.
 existing=[]
 for p in (candidate/'native-dense-candidates').glob('*/job.json'):
  j=read(p);i=j['identity']
  if i.get('sourceJointJobId')==source['jobId'] and i.get('captureSession') and i.get('candidateFrameSha256')==source['identity']['candidateFrameSha256']:
   existing.append((i.get('captureFinishedUnixMs',0),p.parent))
 if existing:return max(existing,key=lambda x:x[0])[1]
 plan_path=candidate/'plan.json'
 if not plan_path.is_file():return None
 plan=read(plan_path);epochs=[]
 for item in plan['inputs']['sessions']:
  session=root/item['sessionId'];sp=session/'session.json'
  m=read(sp);assert m['phase']=='saved' and sha(sp)==item['sessionHash']
  names=[q for q in source['imageEvidence'] if q['name'].startswith(item['sessionId']+'/')]
  if names:epochs.append((m['finished'],session,m,names))
 if not epochs:return None
 _,session,meta,latest=max(epochs,key=lambda x:x[0])
 current={x['id'] for x in latest};train=current-fixed
 if len(train)<3:return None # native MVS has no sufficient source geometry
 evidence=[{**q,'role':'train' if q['id'] in train else 'heldout' if q['id'] in fixed else 'excluded-other-epoch'} for q in source['imageEvidence']]
 ident=dict(source['identity']);ident.update({
 'holdoutImageIds':sorted(q['id'] for q in evidence if q['role']!='train'),
 'fixedEvaluationHoldoutImageIds':sorted(fixed),'excludedOtherEpochImageIds':sorted(q['id'] for q in evidence if q['role']=='excluded-other-epoch'),
 'captureScope':'latest-saved-scan-only; partial coverage; unknown not free','captureSession':session.name,'captureSessionReceiptSha256':sha(session/'session.json'),
 'captureCreatedUnixMs':meta['created'],'captureFinishedUnixMs':meta['finished'],'sourceJointJobId':source['jobId']})
 key=hashlib.sha256(canonical({'identity':ident,'imageEvidence':[{k:v for k,v in q.items() if k!='mtimeNs'} for q in evidence]})).hexdigest()
 job=candidate/'native-dense-candidates'/key;job.mkdir(exist_ok=True);spec={'jobId':key,'identity':ident,'candidateModel':source['candidateModel'],'alignment':source['alignment'],'imageEvidence':evidence,'mapModified':False,'authority':'candidate-only','captureTime':None,'units':source['units']}
 if (job/'job.json').exists():assert read(job/'job.json')==spec
 else:put(job/'job.json',spec)
 if not (job/'status.json').exists():put(job/'status.json',{'phase':'queued-awaiting-native-resource-profile','updated':time.time(),'mapModified':False})
 return job

def station_preview_snapshot():
 current=H/'state/calibration/current-room-map/current.json'
 out=H/'state/calibration/current-room-candidate-preview';receipt=out/'receipt.json';surface=out/'surface.ply'
 try:
  a=read(current);r=read(receipt)
  if a.get('isAuthoritative') and r.get('mapContentSha256')==a['mapContentSha256'] and r.get('sourceCandidateReceiptSha256')==a['sourceCompositionReceipt']['sha256'] and r.get('candidateFrameSha256')==a['mapFrameSha256'] and sha(surface)==r['surface']['sha256']:
   provider=H/'state/calibration/registered-floor-footprint-provider.json';footprint=r.get('floorFootprint',{})
   # Optional derived floor data shares the projection lifecycle, not map authority.
   # A newly configured provider refreshes metadata once; an unavailable native
   # provider is explicit pending evidence, never blocks the valid surface.
   if provider.is_file() and footprint.get('providerConfigSha256')!=sha(provider):return None
   return {'phase':'current-station-preview-unchanged','receipt':str(receipt),'mapContentSha256':a['mapContentSha256'],'surfaceSha256':r['surface']['sha256'],'floorFootprintPhase':footprint.get('phase'),'floorFootprintProviderSha256':footprint.get('providerConfigSha256')}
 except (OSError,ValueError,KeyError):pass
 return None

def ensure_station_preview(job,authority):
 if authority.get('phase') not in ('accepted-current-map','current-map-content-unchanged','already-accepted-current-map','superseded-by-newer-current-map','older-scan-retained-as-evidence'):
  return {'phase':'awaiting-accepted-map'}
 if ready:=station_preview_snapshot():return ready
 current=H/'state/calibration/current-room-map/current.json';out=H/'state/calibration/current-room-candidate-preview'
 normal=H/'state/calibration/normal-light-20261227-2212/scan/final-preparation/normal-to-station-transform.json'
 try:
  native_step([sys.executable,'-B',str(P/'stage_station_surface.py'),'--publish-current',str(current),'--normal-display',str(normal),'--out',str(out)],job/'current-station-preview.log')
  if ready:=station_preview_snapshot():return {**ready,'phase':'current-station-preview-updated'}
  return {'phase':'current-station-preview-failed','detail':'accepted projection did not bind current pointer'}
 except (OSError,RuntimeError,ValueError,KeyError) as e:return {'phase':'current-station-preview-failed','detail':str(e)}

def valid_products(job):
 status_path=job/'temporal-mapping-status.json'
 if status_path.is_file():
  s=read(status_path)
  if s.get('phase')=='candidate-products-ready' and all(Path(p).is_file() for p in s['products'].values()):
   fingerprint=change_provider_fingerprint()
   if s.get('changeProvider',{}).get('fingerprint')==fingerprint:
    room_places=matching_room_places(job)
    if room_places and str(room_places)!=s['products'].get('roomPlaces'):return None
    if not room_places:
     hydra_config=H/'state/calibration/native-hydra-offload-provider.json'
     if hydra_config.is_file() and read(hydra_config).get('enabled') is True:
      desc=job/'native-hydra-offload.json'
      prev_hydra=s.get('nativeHydraProvider',{})
      if not desc.is_file() or prev_hydra.get('state')!=read(desc).get('state'):return None
    cp=s.get('compositionProvider',{});receipt=s['products'].get('composition')
    if receipt and matching_composition(job,Path(s['products']['surface']))==Path(receipt):
     accepted=authority_snapshot(job,Path(receipt))
     previous=s.get('authorityProvider',{})
     if accepted and previous.get('phase') in ('accepted-current-map','current-map-content-unchanged','already-accepted-current-map','superseded-by-newer-current-map','older-scan-retained-as-evidence'):
      preview=station_preview_snapshot()
      if preview and s.get('previewProvider',{}).get('surfaceSha256')==preview['surfaceSha256'] and s.get('previewProvider',{}).get('floorFootprintProviderSha256')==preview['floorFootprintProviderSha256']:return s
      return None
     current=H/'state/calibration/current-room-map/current.json'
     if previous.get('phase')=='current-map-content-unchanged' and current.is_file() and previous.get('currentManifestSha256')==sha(current):
      preview=station_preview_snapshot()
      if preview and s.get('previewProvider',{}).get('surfaceSha256')==preview['surfaceSha256'] and s.get('previewProvider',{}).get('floorFootprintProviderSha256')==preview['floorFootprintProviderSha256']:return s
      return None
    # A pending real composition must remain discoverable by the existing watcher.
    if cp.get('phase')=='native-composition-provider-unavailable' and cp.get('fingerprint')==composition_provider_fingerprint():return s
 return None

def native_step(args,log,cwd=None):
 with log.open('w') as f:
  p=subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,cwd=cwd,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
 if p.returncode:raise RuntimeError(f'{log.name}: exit {p.returncode}')

def ensure_calibrated(job,exe,transform):
 state=read(job/'status.json');spec=read(job/'job.json');candidate=job.parents[1]
 if state['phase']=='calibrated-depth-ready':return 'calibrated-depth-ready'
 phase=run_dense(job,exe,transform)
 if phase!='complete':return phase
 status=read(job/'status.json');out=job/'calibrated-depth';native=job/'native-depth-receipt.json'
 if not native.is_file():put(native,status)
 if not (out/'plane-sweep-receipt.json').is_file():
  native_step([sys.executable,'-B',str(P/'export_native_dense_depth.py'),'--workspace',str(H/status['workspacePath']),'--source-model',str(candidate/spec['candidateModel']),'--job',str(job/'job.json'),'--depth-records',str(native),'--out',str(out)],job/'native-depth-export.log')
 receipt=read(out/'plane-sweep-receipt.json');assert receipt['reference_views']==sum(q['role']=='train' for q in spec['imageEvidence']);status['phase']='calibrated-depth-ready';status['calibratedDepthReceipt']={'path':str((out/'plane-sweep-receipt.json').relative_to(job)),'sha256':sha(out/'plane-sweep-receipt.json')};status['updated']=time.time();put(job/'status.json',status);return 'calibrated-depth-ready'

def matching_product(candidate,kind,depth_sha):
 for p in (candidate/kind).glob('*/receipt.json'):
  try:
   r=read(p)
   if r['evidence']['depthReceiptSha256']==depth_sha and r['isAuthoritative'] is False and all((p.parent/a['name']).is_file() for a in r['artifacts']):return p
  except (OSError,KeyError,ValueError):continue
 return None

def ensure_replay(job,products=None):
 candidate=job.parents[1];spec=read(job/'job.json');products=products or {}
 expected={'job':sha(job/'job.json'),'alignment':sha(candidate/spec['alignment']),**{k:sha(Path(v)) for k,v in products.items()}}
 def find():
  for p in (candidate/'rosbags-candidates').glob('*/receipt.json'):
   try:
    q=read(p)
    if q['identity']['inputReceiptSha256']==expected and q['mapModified'] is False and q['isAuthoritative'] is False and q['exactRoundtrip']==q['rosbagRecords']:return p
   except (OSError,KeyError,ValueError):continue
  return None
 if found:=find():return found
 try:
  args=[sys.executable,'-B',str(P/'native_replay_export.py'),'--job',str(job)]
  for k,v in products.items():args.extend(['--product',f'{k}={v}'])
  native_step(args,job/('standard-replay-products.log' if products else 'standard-replay-registration.log'))
  return find()
 except (OSError,RuntimeError,ValueError):return None
def change_provider_fingerprint():
 provider=H/'research/khronos-native-provider'
 config=provider/'provider.json'
 if not config.is_file():return None
 paths=[config,provider/'run_job_change.py',provider/'prepare_native_job.py',provider/'native_change_candidate.py']
 return hashlib.sha256(canonical({q.name:sha(q) for q in paths if q.is_file()})).hexdigest()

def ensure_change(job):
 provider=H/'research/khronos-native-provider';fingerprint=change_provider_fingerprint()
 if fingerprint is None:return {'phase':'native-change-provider-unavailable','fingerprint':None}
 try:
  # Existing native candidate already carries exact source-depth and executable provenance.
  existing=job/'temporal-mapping-status.json'
  if existing.is_file():
   cached=read(existing).get('changeProvider',{});path=cached.get('receipt')
   if path and Path(path).is_file() and sha(Path(path))==cached.get('sha256'):
    data=read(Path(path));dr=job/'calibrated-depth/plane-sweep-receipt.json'
    config=read(provider/'provider.json')
    if data['evidence']['inputSourceDepthSha256']==sha(dr) and not data['mapModified'] and data['evidence']['nativeExecutableSha256']==config['sha256'] and all(sha(Path(path).parent/x['file'])==x['sha256'] for x in data['artifacts']):
     return {**cached,'fingerprint':fingerprint}
  # A pending exact enrolled compose already performs the native background
  # detector over historical mesh vertices. Do not duplicate it with a local run.
  pending=job/'native-room-compose-offload.json';prior=H/'state/calibration/current-room-map/current.json'
  if pending.is_file() and prior.is_file():
   q=read(pending)
   if q.get('sourceJobSha256')==sha(job/'job.json') and q.get('priorMapSha256')==sha(prior) and q.get('state') in ('queued','awaiting-enrolled-worker','native-composition-candidate-ready'):
    return {'phase':'native-change-awaiting-enrolled-compose','fingerprint':fingerprint,'job':str(pending)}
  # A new local WSL detector is admitted only when measured Windows headroom
  # supports the already observed native working set. Cached evidence needs no WSL.
  import psutil
  ram=round(psutil.virtual_memory().available/1048576)
  if capacity_decision({'ram':{'availableMiB':ram}},ram_mib=2200,realtime_healthy=True)!='ready':
   return {'phase':'native-change-deferred-resource','fingerprint':fingerprint,'availableMiB':ram}
  log=job/'native-change-provider.log'
  native_step([sys.executable,'-B',str(provider/'run_job_change.py'),'--job',str(job),'--root',str(H/'state/room-captures'),'--provider',str(provider/'provider.json'),'--stride','4'],log)
  result=json.loads(log.read_text(encoding='utf-8').splitlines()[-1]);result['fingerprint']=fingerprint
  if result.get('phase')=='native-change-candidate-ready':
   rec=Path(result['receipt']);data=read(rec);dr=job/'calibrated-depth/plane-sweep-receipt.json'
   if sha(rec)!=result['sha256'] or data['evidence']['inputSourceDepthSha256']!=sha(dr) or data['mapModified']:raise ValueError('native change receipt mismatch')
  return result
 except (OSError,RuntimeError,ValueError,KeyError,IndexError) as exc:
  return {'phase':'native-change-provider-failed','fingerprint':fingerprint,'detail':str(exc)}
def composition_provider_fingerprint():
 code=H/'research/khronos-native-code';native=H/'research/khronos-native-provider'
 config=native/'mesh-composition-provider.json'
 paths=[config,code/'prepare_mesh_composition.py',code/'run_mesh_composition.py',code/'run_job_change.py',H/'state/calibration/native-room-compose-offload-provider.json',H/'research/native-camera-stage/native_room_compose_offload.py']
 return hashlib.sha256(canonical({q.name:sha(q) for q in paths if q.is_file()})).hexdigest()

def matching_composition(job,surface):
 if not surface or not surface.is_file():return None
 dr=job/'calibrated-depth/plane-sweep-receipt.json';frame=read(job/'job.json')['identity']['candidateFrameSha256']
 if not dr.is_file():return None
 dsha=sha(dr);ssha=sha(surface)
 prior=H/'state/calibration/current-room-map/current.json';prior_sha=None;selected_sha=None
 if prior.is_file():
  old=read(prior);now=read(job/'job.json')['identity'];finish=old.get('captureFinishedUnixMs',0)
  if old.get('isAuthoritative') and finish<now['captureCreatedUnixMs']:prior_sha=sha(prior)
  elif old.get('isAuthoritative') and finish==now['captureFinishedUnixMs']:selected_sha=old['sourceCompositionReceipt']['sha256']
 for rr in (job.parents[1]/'temporal-mesh-composition-candidates').glob('*/receipt.json'):
  try:
   r=read(rr);i=r['input']
   if r['kind']!='native-khronos-current-historical-composition-candidate' or r['mapModified'] or r['isAuthoritative'] or i['currentNativeDepthSha256']!=dsha or i['currentNativeSurfaceReceiptSha256']!=ssha or r['identity']['candidateFrameSha256']!=frame:continue
   if r['identity']['profile']!='M36':continue
   if selected_sha and sha(rr)!=selected_sha:continue
   if prior_sha and i['oldStatusSha256']!=prior_sha:continue
   if all((rr.parent/x['name']).is_file() and (rr.parent/x['name']).stat().st_size==x['bytes'] and sha(rr.parent/x['name'])==x['sha256'] for x in r['artifacts']):return rr
  except (OSError,KeyError,ValueError):continue
 return None

def composition_frame(job):
 # Reuse the established native registration + reference display coordinate transform.
 candidate=job.parents[1];spec=read(job/'job.json');align=candidate/spec['alignment']
 reference=H/'state/calibration/reference-display-transform.json';out=job/'joint-to-station-transform.json'
 if out.is_file():
  ext=read(out)
  if ext.get('sourceAlignmentSha256')==sha(align) and ext.get('sourceReferenceDisplaySha256')==sha(reference):return out
  raise ValueError('existing job frame transform provenance differs')
 import numpy as np
 a=read(align);ref=read(reference)
 R=np.asarray(a['rotation'],float);t=np.asarray(a['translation'],float);scale=float(a['scale'])
 B=np.asarray(ref['basis'],float);center=np.asarray(ref['center'],float)
 M=np.eye(4);M[:3,:3]=B.T@(scale*R);M[:3,3]=B.T@(t-center)
 if not np.isfinite(M).all() or np.linalg.det(M[:3,:3])<=0:raise ValueError('invalid existing registered frame')
 put(out,{'matrix_column_vector':M.tolist(),'sourceAlignmentSha256':sha(align),'sourceReferenceDisplaySha256':sha(reference),'formula':'display = reference_to_station @ joint_to_reference @ joint_point','stage_only':True})
 return out

def defer_to_enrolled_room_worker(job,surface,change,reason,fingerprint):
 # Existing owner-enrolled M1 calibration channel only when its explicit
 # native-room-compose provider has been installed. No new listener here.
 config=H/'state/calibration/native-room-compose-offload-provider.json'
 native_camera=H/'research/native-camera-stage';code=H/'research/khronos-native-code'
 if not config.is_file() or not (native_camera/'native_room_compose_offload.py').is_file():
  return {'phase':'native-composition-deferred-resource','fingerprint':fingerprint,'provider':'local-WSL; verified external native candidate may be imported','detail':reason}
 try:
  m=read(config)
  if m.get('kind')!='existing-enrolled-calibration-worker' or m.get('enabled') is not True:
   return {'phase':'native-composition-deferred-resource','fingerprint':fingerprint,'detail':reason}
  prior=H/'state/calibration/current-room-map/current.json'
  if not prior.is_file():return {'phase':'native-composition-awaiting-accepted-prior','fingerprint':fingerprint}
  previous=read(prior);spec=read(job/'job.json')['identity']
  if not previous.get('isAuthoritative') or previous['captureFinishedUnixMs']>=spec['captureCreatedUnixMs']:return {'phase':'native-composition-awaiting-earlier-accepted-prior','fingerprint':fingerprint}
  frame=composition_frame(job);pending=job/'native-room-compose-offload.json'
  if pending.is_file():
   q=read(pending)
   if q['sourceJobSha256']==sha(job/'job.json') and q.get('priorMapSha256')==sha(prior) and q.get('currentSurfaceReceiptSha256')==sha(surface) and q.get('nativeExecutableSha256')==m['nativeExecutableSha256'] and q.get('frameTransformSha256')==sha(frame):
    return {'phase':'native-composition-enrolled-offload-'+q['state'],'fingerprint':fingerprint,'job':str(pending),'bundleSha256':q['bundleSha256'],'bundleBytes':q['bundleBytes'],'detail':reason}
  if change.get('phase')=='native-change-candidate-ready':
   rays=Path(read(Path(change['receipt']))['preparedEvidencePath'])
  else:
   # Same calibrated source export, no WSL detector or duplicate MVS.
   log=job/'native-room-compose-ray-preparation.log'
   native_step([sys.executable,'-B',str(code/'run_job_change.py'),'--job',str(job),'--root',str(H/'state/room-captures'),'--prepare-only','--stride','4'],log)
   exported=json.loads(log.read_text(encoding='utf-8').splitlines()[-1])
   if exported.get('phase')!='native-change-input-ready':return {'phase':'native-composition-awaiting-calibrated-rays','fingerprint':fingerprint}
   rays=Path(exported['prepared'])
  sys.path.insert(0,str(native_camera))
  try:
   from native_room_compose_offload import enqueue_completed_scan
   r=enqueue_completed_scan(job=job/'job.json',surface_receipt=surface,prepared_rays=rays,frame_transform=frame,prior_manifest=prior,native_executable_sha256=m['nativeExecutableSha256'])
  finally:sys.path.pop(0)
  return {'phase':'native-composition-enrolled-offload-'+r['state'],'fingerprint':fingerprint,'job':str(pending),'bundleSha256':r['bundleSha256'],'bundleBytes':r['bundleBytes'],'detail':reason}
 except (OSError,RuntimeError,ValueError,KeyError,IndexError,ImportError) as exc:
  return {'phase':'native-composition-enrolled-offload-failed','fingerprint':fingerprint,'detail':str(exc)}

def ensure_composition(job,surface,change):
 fingerprint=composition_provider_fingerprint()
 if existing:=matching_composition(job,surface):
  expected=read(existing)['input']['jointToStationSha256'];frames=[job/'joint-to-station-transform.json',job.parents[1]/'joint-to-station-transform.json']
  frame=next((str(q) for q in frames if q.is_file() and sha(q)==expected),None)
  if not frame:raise ValueError('native composition has no exact matching frame transform')
  return {'phase':'native-composition-candidate-ready','fingerprint':fingerprint,'receipt':str(existing),'sha256':sha(existing),'frameTransform':frame,'reusedNativeCandidate':True}
 code=H/'research/khronos-native-code';native=H/'research/khronos-native-provider';provider=native/'mesh-composition-provider.json'
 if not surface:return {'phase':'native-composition-awaiting-measured-evidence','fingerprint':fingerprint}
 if not all(x.is_file() for x in (provider,code/'prepare_mesh_composition.py',code/'run_mesh_composition.py')):
  if (H/'state/calibration/native-room-compose-offload-provider.json').is_file():return defer_to_enrolled_room_worker(job,surface,change,'local native provider unavailable',fingerprint)
  return {'phase':'native-composition-provider-unavailable','fingerprint':fingerprint}
 if change.get('phase')!='native-change-candidate-ready':
  if change.get('phase') in ('native-change-deferred-resource','native-change-provider-unavailable','native-change-awaiting-enrolled-compose'):
   return defer_to_enrolled_room_worker(job,surface,change,change['phase'],fingerprint)
  return {'phase':'native-composition-awaiting-measured-evidence','fingerprint':fingerprint}
 current=H/'state/calibration/current-room-map/current.json'
 if not current.is_file():return {'phase':'native-composition-awaiting-accepted-prior','fingerprint':fingerprint}
 try:
  prior=read(current);spec=read(job/'job.json')['identity'];previous=int(prior['captureFinishedUnixMs'])
  if not prior['isAuthoritative'] or previous>=spec['captureCreatedUnixMs']:return {'phase':'native-composition-awaiting-earlier-accepted-prior','fingerprint':fingerprint}
  # Existing serialized native mapping lane. The same observed host memory admission
  # applies only to the local WSL path, not to the native estimator's evidence.
  import psutil
  ram=round(psutil.virtual_memory().available/1048576)
  if capacity_decision({'ram':{'availableMiB':ram}},ram_mib=2200,realtime_healthy=True)!='ready':
   return {**defer_to_enrolled_room_worker(job,surface,change,'measured local Windows native headroom unavailable',fingerprint),'availableMiB':ram}
  old=next(x for x in prior['canonicalAssets'] if x['name']=='composed-native-candidate.ply')
  rays=Path(read(Path(change['receipt']))['preparedEvidencePath']);joint=composition_frame(job)
  identity={'priorManifestSha256':sha(current),'currentSurfaceSha256':sha(surface),'rayInputSha256':sha(rays/'receipt.json'),'jointToStationSha256':sha(joint),'prepareSourceSha256':sha(code/'prepare_mesh_composition.py')}
  key=hashlib.sha256(canonical(identity)).hexdigest();inp=job/('historical-current-mesh-input-'+key)
  if not (inp/'receipt.json').is_file():
   # Interrupted prep never becomes a complete input. Use a fresh staging path.
   import tempfile
   stage=Path(tempfile.mkdtemp(prefix='.native-composition-input-',dir=job))
   dst=stage/'mesh'
   native_step([sys.executable,'-B',str(code/'prepare_mesh_composition.py'),'--prepared',str(rays),'--old-mesh',old['path'],'--old-status',str(current),'--old-sha256',old['sha256'],'--normal-to-station',prior['frameTransform']['path'],'--joint-to-station',str(joint),'--current-receipt',str(surface),'--prior-upper-ns',str(previous*1000000),'--prior-bound-source','Previous accepted native composed map capture finish, conservative upper bound; original source provenance preserved.','--simplifier-path',str(native/'mesh-deps'),'--target-faces','60000','--out',str(dst)],job/'native-composition-preparation.log')
   if inp.exists():raise ValueError('incomplete prior native input path already exists')
   dst.rename(inp);stage.rmdir()
  ram=round(psutil.virtual_memory().available/1048576)
  if capacity_decision({'ram':{'availableMiB':ram}},ram_mib=2200,realtime_healthy=True)!='ready':
   return {**defer_to_enrolled_room_worker(job,surface,change,'measured local Windows native headroom after prep unavailable',fingerprint),'availableMiB':ram,'preparedInput':str(inp)}
  native_step([sys.executable,'-B',str(code/'run_mesh_composition.py'),'--mesh-input',str(inp),'--rays',str(rays),'--provider',str(provider),'--output-root',str(job.parents[1]/'temporal-mesh-composition-candidates'),'--profile','M36'],job/'native-composition.log')
  found=matching_composition(job,surface)
  if not found:raise ValueError('native composition output did not match exact current scan')
  return {'phase':'native-composition-candidate-ready','fingerprint':fingerprint,'receipt':str(found),'sha256':sha(found),'frameTransform':str(joint),'reusedNativeCandidate':False}
 except (OSError,RuntimeError,ValueError,KeyError,IndexError,StopIteration) as exc:
  return {'phase':'native-composition-provider-failed','fingerprint':fingerprint,'detail':str(exc)}

def matching_room_places(job):
 dr=job/'calibrated-depth/plane-sweep-receipt.json';jp=job/'job.json'
 if not dr.is_file():return None
 spec=read(jp)['identity'];dsha=sha(dr);jsha=sha(jp)
 for rr in (job.parents[1]/'hydra-room-place-candidates').glob('*/receipt.json'):
  try:
   r=read(rr);i=r['identity']
   if r['kind']!='candidate-native-hydra-room-place-geometry' or r['mapModified'] or r['isAuthoritative'] or not r['rooms'] or not r['places']:continue
   if i['sourceJobSha256']!=jsha or i['sourceDepthReceiptSha256']!=dsha or i['candidateFrameSha256']!=spec['candidateFrameSha256'] or i['captureSession']!=spec['captureSession']:continue
   if all((rr.parent/x['name']).is_file() and sha(rr.parent/x['name'])==x['sha256'] for x in r['artifacts']):return rr
  except (OSError,KeyError,ValueError):continue
 return None

def ensure_native_hydra(job):
 if found:=matching_room_places(job):
  return {'phase':'native-hydra-candidate-ready','state':'native-hydra-candidate-ready','receipt':str(found),'sha256':sha(found),'reusedNativeCandidate':True}
 config=H/'state/calibration/native-hydra-offload-provider.json';camera=H/'research/native-camera-stage';code=H/'research/khronos-native-code';provider=H/'research/hydra-room-provider'
 if not config.is_file() or not (camera/'native_hydra_job.py').is_file():return {'phase':'native-hydra-provider-unavailable'}
 try:
  c=read(config)
  if c.get('kind')!='existing-enrolled-calibration-worker' or c.get('enabled') is not True:return {'phase':'native-hydra-provider-unavailable'}
  desc=job/'native-hydra-offload.json';dr=job/'calibrated-depth/plane-sweep-receipt.json'
  if desc.is_file():
   q=read(desc)
   if q['sourceJobSha256']==sha(job/'job.json') and q['sourceDepthReceiptSha256']==sha(dr):
    return {'phase':'native-hydra-enrolled-'+q['state'],'state':q['state'],'job':str(desc),'receipt':q.get('receipt'),'bundleSha256':q['bundleSha256']}
  # Reuse the exact existing calibrated chronology export even when the local
  # native sparse detector was resource-deferred; no additional camera capture.
  native_step([sys.executable,'-B',str(code/'run_job_change.py'),'--job',str(job),'--root',str(H/'state/room-captures'),'--prepare-only','--stride','4'],job/'native-hydra-timeline-preparation.log')
  depth=job/'hydra-depth-only-input.zip'
  if not depth.is_file():
   import tempfile
   with tempfile.TemporaryDirectory(prefix='.native-hydra-input-',dir=job) as td:
    tmp=Path(td)/'depth.zip'
    native_step([sys.executable,'-B',str(provider/'prepare_depth_only.py'),'--job',str(job),'--out',str(tmp)],job/'native-hydra-depth-preparation.log')
    tmp.rename(depth)
  sys.path.insert(0,str(camera))
  try:
   from native_hydra_job import enqueue_hydra
   q=enqueue_hydra(job,depth,c)
  finally:sys.path.pop(0)
  return {'phase':'native-hydra-enrolled-'+q['state'],'state':q['state'],'job':str(desc),'bundleSha256':q['bundleSha256']}
 except (OSError,RuntimeError,ValueError,KeyError,IndexError,ImportError,AssertionError) as exc:
  return {'phase':'native-hydra-provider-failed','detail':str(exc)}

def authority_snapshot(job,receipt):
 current=H/'state/calibration/current-room-map/current.json'
 if not current.is_file():return None
 try:
  a=read(current);i=read(job/'job.json')['identity']
  if not a['isAuthoritative']:return None
  if a['captureFinishedUnixMs']>i['captureFinishedUnixMs']:
   return {'phase':'superseded-by-newer-current-map','current':str(current),'currentManifestSha256':sha(current),'mapContentSha256':a['mapContentSha256'],'mapModified':False}
  if a['sourceCompositionReceipt']['sha256']==sha(receipt) and a['sourceScanJob']['sha256']==sha(job/'job.json'):
   return {'phase':'already-accepted-current-map','current':str(current),'currentManifestSha256':sha(current),'mapContentSha256':a['mapContentSha256'],'mapModified':False}
 except (OSError,KeyError,ValueError):return None
 return None

def ensure_authority(job,composition):
 if composition.get('phase')!='native-composition-candidate-ready':
  return {'phase':'awaiting-native-composed-map','mapModified':False}
 candidate=Path(composition['receipt'])
 if current:=authority_snapshot(job,candidate):return current
 # The owner selected continual automatic native map refinement. Independent
 # comparison is diagnostics; genuine physical changes need not match old views.
 root=H/'state/calibration/current-room-map'
 evaluation=job/'native-composition-evaluation/receipt.json'
 if not evaluation.is_file():
  evaluation=job.parents[1]/'temporal-mesh-composition-provenance'/candidate.parent.name/'independent-evaluation.json'
 try:
  if evaluation.is_file():
   d=read(evaluation)
   if d.get('candidateReceiptSha256')!=sha(candidate) or d.get('jobSha256')!=sha(job/'job.json'):evaluation=None
  else:evaluation=None
  from current_map_authority import accept_composed_map
  result=accept_composed_map(current=root/'current.json',archive_dir=root/'weekly',composition_receipt=candidate,job=job/'job.json',frame_transform=Path(composition['frameTransform']),evaluation_receipt=evaluation,selection_basis='Owner-approved automatic native composition of validated current measured surface and retained native-unobserved historical coverage; heldout comparison is diagnostic.')
  pointer=root/'current.json'
  return {**result,'currentManifestSha256':sha(pointer) if pointer.is_file() else None,'diagnosticComparison':str(evaluation) if evaluation else None}
 except (OSError,RuntimeError,ValueError,KeyError,IndexError) as exc:
  return {'phase':'native-map-authority-failed','detail':str(exc),'mapModified':False}

def run_current(job,exe,transform):
 if ready:=valid_products(job):return ready
 candidate=job.parents[1];sfile=job/'temporal-mapping-status.json';spec=read(job/'job.json')
 with exclusive_resource(H/'state/runtime-leases/current-scan-mapping.lock') as held:
  if not held:return {'phase':'defer_mapping_lease'}
  replay=ensure_replay(job)
  phase=ensure_calibrated(job,exe,transform)
  if phase!='calibrated-depth-ready':return {'phase':phase}
  dr=job/'calibrated-depth/plane-sweep-receipt.json';dsha=sha(dr);assert dsha==read(job/'status.json')['calibratedDepthReceipt']['sha256']
  identity=spec['identity'];model=candidate/spec['candidateModel'];vx=H/'research/vx-native';octo=H/'research/octo-native';binroot=octo/'build'
  config=read(H/'state/calibration/native-fusion-resolution.json');alignment=read(candidate/spec['alignment']);resolution=config['incumbentMapUnitsPerVoxel']/alignment['scale'];assert resolution>0
  vxreceipt=matching_product(candidate,'voxblox-candidates',dsha);ocreceipt=matching_product(candidate,'occupancy-candidates',dsha)
  native= vx/'native-voxblox-box/build-nmake-mt/native_voxblox_proof.exe'
  if not vxreceipt and native.is_file():
   put(sfile,{'phase':'native-current-surface','mapModified':False})
   native_step([sys.executable,'-B','-u',str(vx/'native_voxblox_candidate.py'),'--candidate',str(candidate),'--model',str(model),'--depth-receipt',str(dr),'--native',str(native),'--resolution',str(resolution),'--mode','merged','--esdf','--work-root',str(vx/'fusion-work')],job/'current-surface.log')
   vxreceipt=matching_product(candidate,'voxblox-candidates',dsha)
  if not ocreceipt and (binroot/'native_octomap.exe').is_file() and (binroot/'native_octomap_export.exe').is_file():
   put(sfile,{'phase':'native-current-occupancy','mapModified':False})
   frame=job/'current-frame-contract.json';put(frame,{'joint_candidate_content_sha256':identity['candidateFrameSha256'],'source_file_sha256':identity['sparseSha256'],'scope':'Exact existing registered map frame; unscaled'})
   native_step([sys.executable,'-B','-u',str(octo/'octomap-box-stage/occupancy_candidate.py'),'--candidate',str(candidate),'--model',str(model),'--depth-receipt',str(dr),'--frame-contract',str(frame),'--integrator',str(binroot/'native_octomap.exe'),'--exporter',str(binroot/'native_octomap_export.exe'),'--resolution',str(resolution)],job/'current-occupancy.log')
   ocreceipt=matching_product(candidate,'occupancy-candidates',dsha)
  products={'depth':str(dr)}
  if vxreceipt:products['surface']=str(vxreceipt)
  if ocreceipt:products['occupancy']=str(ocreceipt)
  existing_composition=matching_composition(job,vxreceipt)
  old_change=read(sfile).get('changeProvider',{}) if sfile.is_file() else {}
  if existing_composition and old_change.get('phase')!='native-change-candidate-ready':
   change={'phase':'native-background-change-evidence-in-composed-map','fingerprint':change_provider_fingerprint(),'compositionReceipt':str(existing_composition),'scope':'Native historical mesh vertex states already exist; no duplicate sparse-only classification.'}
  else:change=ensure_change(job)
  if change.get('phase')=='native-change-candidate-ready':products['change']=change['receipt']
  composition=ensure_composition(job,vxreceipt,change)
  if composition.get('phase')=='native-composition-candidate-ready':products['composition']=composition['receipt']
  authority=ensure_authority(job,composition)
  preview=ensure_station_preview(job,authority)
  hydra=ensure_native_hydra(job)
  if room_places:=matching_room_places(job):products['roomPlaces']=str(room_places)
  replay=ensure_replay(job,products) or replay
  if replay:products['replay']=str(replay)
  phase='candidate-products-ready' if vxreceipt and ocreceipt else 'candidate-products-partial'
  result={'phase':phase,'updated':time.time(),'captureSession':identity['captureSession'],'captureCreatedUnixMs':identity['captureCreatedUnixMs'],'captureFinishedUnixMs':identity['captureFinishedUnixMs'],'mapFrameSha256':identity['candidateFrameSha256'],'sourceDepthSha256':dsha,'products':products,'changeProvider':change,'compositionProvider':composition,'authorityProvider':authority,'previewProvider':preview,'nativeHydraProvider':hydra,'authority':'Native candidate evidence remains immutable; single accepted current map pointer advances automatically after validated composition; historical unknown retained.','mapModified':bool(authority.get('mapModified'))}
  put(sfile,result);return result

def main():
 p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path,required=True);p.add_argument('--source-job',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--colmap',type=Path);p.add_argument('--transform',type=Path);p.add_argument('--run',action='store_true');a=p.parse_args()
 j=plan_current(a.candidate,a.source_job.resolve(),a.root.resolve())
 if not j:print(json.dumps({'phase':'no-registered-current-scan-candidate'}));return
 if a.run:result=run_current(j,a.colmap.resolve(),a.transform.resolve())
 else:result={'phase':read(j/'status.json')['phase'],'products':valid_products(j)}
 print(json.dumps({'job':str(j),**result}))
if __name__=='__main__':main()

