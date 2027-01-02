"""Candidate-only scan semantic evidence; existing provider interface, no graph writes."""
import hashlib,json,os,math,ipaddress,time,sys
from pathlib import Path
import numpy as np

def digest(b):return hashlib.sha256(b).hexdigest()
def read(p):return json.loads(Path(p).read_bytes())
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def put(p,v):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp')
 tmp.write_bytes(canonical(v));os.replace(tmp,p)

def plan(job):
 job=Path(job);st=read(job/'status.json');spec=read(job/'job.json')
 if st['phase']!='calibrated-depth-ready':return None
 d=job/'calibrated-depth/plane-sweep-receipt.json';raw=d.read_bytes();r=json.loads(raw)
 sha=digest(raw);assert st['calibratedDepthReceipt']['sha256']==sha
 assert r['sourceJobId']==spec['jobId'] and r['candidateFrameSha256']==spec['identity']['candidateFrameSha256']
 rows=r['viewrows'];assert len(rows)==r['reference_views']==len({x['image_id'] for x in rows})
 train={x['id']:x['sha256'] for x in spec['imageEvidence'] if x['role']=='train'}
 assert set(train)=={x['image_id'] for x in rows}
 for x in rows:
  assert x['sourceSha256']==train[x['image_id']] and x['file']==Path(x['file']).name
  assert 0<=x['valid_pixel_count']<=x['total_pixel_count']
 manifest={'kind':'scan-semantic-candidate-plan','sourceDepthReceiptSha256':sha,'candidateFrameSha256':r['candidateFrameSha256'],'sourceJobId':spec['jobId'],'units':spec['units'],'captureTime':r.get('captureTime'),'captureFinishedUnixMs':spec['identity']['captureFinishedUnixMs'],'viewrows':[x for x in rows if x['valid_pixel_count']>0],'spatialAssociation':'deferred: no qualified native metric association runtime supplied','graphModified':False,'mapModified':False}
 path=job/'scan-semantic-evidence'/sha/'plan.json'
 if path.exists():assert read(path)==manifest
 else:put(path,manifest)
 return path


def measured_surface(depth,valid,mask,K,R,t):
 """Exact native undistorted pinhole observation in the declared COLMAP frame.
 No metric jitter/downsample/denoise; no inferred coordinates or identity.
 """
 assert depth.shape==valid.shape==mask.shape and np.isfinite(K).all()
 assert np.isfinite(R).all() and np.isfinite(t).all() and np.allclose(R.T@R,np.eye(3),atol=1e-5,rtol=0) and np.linalg.det(R)>0
 pixels=np.nonzero(mask&valid)
 if not len(pixels[0]):return np.empty((0,3),np.float64)
 rays=np.linalg.solve(K.astype(np.float64),np.vstack((pixels[1],pixels[0],np.ones(len(pixels[0]))))).T
 cam=rays*depth[pixels][:,None]
 # Native exporter stores x_camera=R x_world+t. Row-vector inverse.
 points=(cam-t.astype(np.float64))@R.astype(np.float64)
 assert points.shape==(len(pixels[0]),3) and np.isfinite(points).all()
 return np.ascontiguousarray(points)

def surface_evidence(folder,rid,basis,mask,bitmap,depth,valid,K,R,t,units):
 meta=folder/(rid+'.surface.json');artifact=folder/(rid+'.surface.npy')
 points=measured_surface(depth,valid,bitmap,K,R,t)
 support={'kind':'same-exposure-mask-relative-surface','basis':basis,'regionId':rid,'sourceMaskSha256':mask['maskSha256'],'units':units,'pointCount':len(points),'surfacePointsSha256':digest(points.tobytes()),'identityVerified':False,'graphModified':False,'mapModified':False}
 if len(points):
  support['bounds']={'min':points.min(axis=0).tolist(),'max':points.max(axis=0).tolist()}
  support['centroid']=points.mean(axis=0).tolist()
 else:support['bounds']=support['centroid']=None
 if meta.exists():
  v=read(meta);assert all(v[k]==x for k,x in support.items()) and digest(artifact.read_bytes())==v['artifactSha256'];return v
 folder.mkdir(parents=True,exist_ok=True);tmp=artifact.with_suffix('.tmp')
 with tmp.open('wb')as f:np.save(f,points,allow_pickle=False)
 os.replace(tmp,artifact);support['artifact']=artifact.name;support['artifactSha256']=digest(artifact.read_bytes());put(meta,support);return support

def verified_index(root,x,plan_sha,qualified):
 try:
  if x.get('planSha256',plan_sha)!=plan_sha or x['viewId'] not in qualified:return False
  key=x['key'];assert len(key)==64 and int(key,16)>=0
  folder=root/key;mp=folder/'masks.json';assert digest(mp.read_bytes())==x['maskReceiptSha256']
  mask=read(mp);assert mask['basis']['viewId']==x['viewId'] and len(mask['masks'])==len(x['features'])
  for entry in x['features']:
   for name,sha in [('file','sha256'),('relativeSurfaceReceipt','relativeSurfaceReceiptSha256')]:
    f=entry[name];assert Path(f).name==f and digest((folder/f).read_bytes())==entry[sha]
   surface=read(folder/entry['relativeSurfaceReceipt']);assert surface['basis']==mask['basis'] and surface['pointCount']==entry['pointCount']
   f=surface['artifact'];assert Path(f).name==f and (folder/f).is_file()
  return True
 except (OSError,KeyError,TypeError,ValueError,AssertionError):return False

def prepare_semantic_job(job,state):
 p=plan(job)
 if p is None:return {'phase':'awaiting-calibrated-depth'}
 m=read(p);folder=p.parent;marker=folder/'candidate-status.json';plan_sha=digest(p.read_bytes());qualified={z['image_id'] for z in m['viewrows']}
 cfg=Path(state)/'instance-segment-provider.json';configured=False;local=False;owner_private=False
 try:
  v=read(cfg);configured=v.get('capability')=='instance-segmentation' and v.get('model')=='LibreYOLO26n-seg' and v.get('semanticModel')=='ConceptGraphs-CLIP-B32'
  local=configured and v.get('host') in ('localhost','127.0.0.1','::1')
  try:owner_private=configured and ipaddress.ip_address(v['host']).is_private and type(v['port']) is int and 1<=v['port']<=65535 and len(v['serverPin'])==64 and int(v['serverPin'],16)>=0
  except (ValueError,KeyError,TypeError):pass
 except (OSError,ValueError):pass
 indexes={}
 for f in folder.glob('view-index/*/*.json'):
  try:
   x=read(f)
   if verified_index(folder,x,plan_sha,qualified):
    indexes.setdefault(f.parent.name,set()).add(x['viewId'])
  except (OSError,ValueError,KeyError):continue
 completed=max((len(x)for x in indexes.values()),default=0)
 receipt=folder/'receipt.json';done=False
 if receipt.is_file():
  try:
   q=read(receipt);done=q['planSha256']==plan_sha and {x['viewId'] for x in q['views']}==qualified and len(q['views'])==len(qualified) and all(verified_index(folder,x,plan_sha,qualified) for x in q['views']) and not q['graphModified'] and not q['mapModified']
  except (OSError,ValueError,KeyError):pass
 result={'kind':'scan-semantic-candidate-status','phase':'scan-semantic-evidence-ready'if done else 'awaiting-existing-semantic-provider'if not configured else 'awaiting-authorized-private-raster-provider'if not (local or owner_private) else 'awaiting-measured-provider-admission','planSha256':plan_sha,'sourceDepthReceiptSha256':m['sourceDepthReceiptSha256'],'candidateFrameSha256':m['candidateFrameSha256'],'units':m['units'],'qualifiedViews':len(m['viewrows']),'completedViewReceipts':completed,'providerConfigured':configured,'providerEndpointLocal':local,'configuredPrivatePinnedRoute':owner_private,'metricAssociationQualified':False,'graphModified':False,'mapModified':False}
 if not marker.exists()or read(marker)!=result:put(marker,result)
 return result

def run_admitted_batch(job,state,provider,*,view_ids,worker_health,profile,raw_resident_local,realtime_healthy,authorized_owner_private_route=False):
 """Existing cooperative scan resource lease and measured capacity. No new transport.
 Caller supplies verified normal worker health/profile, not inferred or user-spoofed fields.
 """
 from perception_scheduler import capacity_decision,exclusive_resource
 report=prepare_semantic_job(job,state)
 if not ((raw_resident_local and report.get('providerEndpointLocal')) or (authorized_owner_private_route and report.get('configuredPrivatePinnedRoute'))):return {**report,'admission':'defer_raster_residency'}
 try:
  assert profile['maskModelSha256']==provider.MODEL_SHA256 and profile['semanticModelSha256']==provider.SEMANTIC_WEIGHT_SHA
  assert isinstance(profile['ramMiB'],int)and profile['ramMiB']>0 and isinstance(profile['gpuMiB'],int)and profile['gpuMiB']>=0
  f=Path(profile['profileReceiptPath']);assert digest(f.read_bytes())==profile['profileReceiptSha256']
 except (OSError,KeyError,TypeError,AssertionError):return {**report,'admission':'awaiting_measured_semantic_profile'}
 decision=capacity_decision(worker_health,ram_mib=profile['ramMiB'],gpu_mib=profile['gpuMiB'],realtime_healthy=realtime_healthy is True)
 if decision!='ready':return {**report,'admission':decision}
 with exclusive_resource(Path(state)/'runtime-leases/current-scan-mapping.lock') as held:
  if not held:return {**report,'admission':'defer_existing_scan_resource_lease'}
  return run(job,state,provider,admitted=True,view_ids=view_ids)

def next_qualified_view(job,provider):
 """Deterministic native receipt order, skip only exact completed current-model indexes."""
 p=plan(job)
 if p is None:return None
 import cv2
 m=read(p);model=dict(maskModelSha256=provider.MODEL_SHA256,semanticModelSha256=provider.SEMANTIC_WEIGHT_SHA,semanticUpstream=provider.SEMANTIC_UPSTREAM,semanticSourceSha256=provider.SEMANTIC_SOURCE_SHA,encoder='cv2 PNG '+cv2.__version__)
 model_key=digest(canonical(model));plan_sha=digest(p.read_bytes());all_ids={x['image_id']for x in m['viewrows']}
 for row in m['viewrows']:
  view_id=row['image_id'];idx=p.parent/'view-index'/model_key/(str(view_id)+'.json')
  if idx.is_file():
   try:
    x=read(idx)
    if x['viewId']==view_id and verified_index(p.parent,x,plan_sha,all_ids):continue
   except (OSError,ValueError,KeyError):pass
  return view_id
 return None

def automatic_semantic_tick(job,state,provider,*,worker_health,profile,realtime_healthy,authorized_owner_private_route):
 """One current-model view per actual existing normal worker admission; no scheduler created."""
 selected=next_qualified_view(job,provider)
 if selected is None:return prepare_semantic_job(job,state)
 return run_admitted_batch(job,state,provider,view_ids=[selected],worker_health=worker_health,profile=profile,raw_resident_local=False,realtime_healthy=realtime_healthy,authorized_owner_private_route=authorized_owner_private_route)

def run(job,state,provider,*,admitted=False,view_ids=None):
 """Caller supplies existing scheduler admission. No network call without it.
 Cache each completed mask/feature checkpoint; failures leave previous receipts intact.
 """
 p=plan(job)
 if p is None:return {'phase':'awaiting-calibrated-depth'}
 if not admitted:return {'phase':'scan-semantic-provider-awaiting-admission','plan':str(p)}
 import cv2
 m=read(p);root=p.parent;views=[]
 model=dict(maskModelSha256=provider.MODEL_SHA256,semanticModelSha256=provider.SEMANTIC_WEIGHT_SHA,semanticUpstream=provider.SEMANTIC_UPSTREAM,semanticSourceSha256=provider.SEMANTIC_SOURCE_SHA,encoder='cv2 PNG '+cv2.__version__)
 plan_sha=digest(p.read_bytes());model_key=digest(canonical(model));all_ids={x['image_id']for x in m['viewrows']};selected=all_ids if view_ids is None else set(view_ids)
 if not selected or not selected<=all_ids:raise ValueError('Batch must select existing qualified receipt views')
 index_dir=root/'view-index'/model_key
 for row in m['viewrows']:
  if row['image_id'] not in selected:continue
  artifact=Path(job)/'calibrated-depth'/row['file'];raw_npz=artifact.read_bytes();assert digest(raw_npz)==row['sha256']
  import io
  with np.load(io.BytesIO(raw_npz),allow_pickle=False) as z:
   rgb=z['rgb'];depth=z['depth'];valid=z['valid'];assert str(z['source_sha256'].item())==row['sourceSha256']
   assert rgb.dtype==np.uint8 and rgb.shape==(*valid.shape,3) and depth.shape==valid.shape
   assert int(valid.sum())==row['valid_pixel_count'] and valid.size==row['total_pixel_count']
   assert np.isfinite(depth[valid]).all() and (depth[valid]>0).all()
   for name,shape in [('K',(3,3)),('R',(3,3)),('t',(3,))]:assert z[name].shape==shape and np.isfinite(z[name]).all()
   K,R,t=(z[name].copy()for name in ('K','R','t'))
   ok,png=cv2.imencode('.png',cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR));assert ok
   raw=png.tobytes();assert np.array_equal(cv2.cvtColor(cv2.imdecode(png,cv2.IMREAD_COLOR),cv2.COLOR_BGR2RGB),rgb)
  ih=digest(raw)
  basis={'sourceDepthReceiptSha256':m['sourceDepthReceiptSha256'],'candidateFrameSha256':m['candidateFrameSha256'],'viewId':row['image_id'],'sourceImageSha256':row['sourceSha256'],'depthArtifactSha256':row['sha256'],'imageSha256':ih,**model}
  key=digest(canonical(basis));folder=root/key
  # Observation timestamp labels the saved scan epoch, never physical frame exposure.
  from datetime import datetime,timezone
  stamp=datetime.fromtimestamp(m['captureFinishedUnixMs']/1000,timezone.utc).isoformat().replace('+00:00','Z')
  view={'source':'saved-scan:'+m['sourceJobId']+':'+str(row['image_id']),'observedAt':stamp,'sha256':ih,'width':rgb.shape[1],'height':rgb.shape[0]}
  mp=folder/'masks.json'
  if mp.exists():receipt=read(mp);assert receipt['basis']==basis
  else:
   data=provider.request(view,raw,state=state)
   decoded=provider.instances(data)
   native=[x for x in data['instances'] if x['label']!='person'];assert len(native)==len(decoded)
   masks=[]
   for n,d in zip(native,decoded):
    bitmap=d['mask'];assert bitmap.shape==valid.shape and d['label']==n['label']
    masks.append({'native':n,'maskSha256':digest(np.ascontiguousarray(bitmap).tobytes()),'validDepthPixels':int((bitmap&valid).sum())})
   receipt={'basis':basis,'masks':masks,'captureTime':None,'observationTimeBasis':'saved scan epoch end, not physical exposure'}
   put(mp,receipt)
  feature_receipts=[]
  for mask in receipt['masks']:
   n=mask['native'];assert n['label']!='person';b=n['bboxNormalized'];w,h=view['width'],view['height']
   assert len(b)==4 and all(math.isfinite(x) and 0<=x<=1 for x in b)
   bounds=[math.floor(b[0]*w),math.floor(b[1]*h),math.ceil(b[2]*w),math.ceil(b[3]*h)];assert bounds[0]<bounds[2] and bounds[1]<bounds[3]
   rid=digest(canonical({'basis':basis,'maskSha256':mask['maskSha256'],'label':n['label'],'bounds':bounds}))
   fp=folder/(rid+'.json')
   if fp.exists():f=read(fp);assert f['basis']==basis and f['regionId']==rid
   else:
    result,_=provider.semantic_request(view,raw,{'maskArtifactId':rid,'bounds':bounds,'label':n['label']},[n['label']],state=state)
    f={'basis':basis,'regionId':rid,'sourceMaskSha256':mask['maskSha256'],'validDepthPixels':mask['validDepthPixels'],'result':result,'graphModified':False}
    put(fp,f)
   decoded=provider.instances({'frameWidth':w,'frameHeight':h,'instances':[n]});assert len(decoded)==1
   bitmap=decoded[0]['mask'];assert digest(np.ascontiguousarray(bitmap).tobytes())==mask['maskSha256']
   surface=surface_evidence(folder,rid,basis,mask,bitmap,depth,valid,K,R,t,m['units'])
   feature_receipts.append({'file':fp.name,'sha256':digest(fp.read_bytes()),'relativeSurfaceReceipt':rid+'.surface.json','relativeSurfaceReceiptSha256':digest((folder/(rid+'.surface.json')).read_bytes()),'pointCount':surface['pointCount']})
  entry={'viewId':row['image_id'],'key':key,'maskReceiptSha256':digest(mp.read_bytes()),'features':feature_receipts}
  views.append(entry);put(index_dir/(str(row['image_id'])+'.json'),{**entry,'planSha256':plan_sha})
 # Keep per-view receipts durable; never infer completion from an admitted batch alone.
 completed=[]
 for row in m['viewrows']:
  idx=index_dir/(str(row['image_id'])+'.json')
  if idx.is_file():
   try:
    x=read(idx)
    if x['viewId']==row['image_id'] and verified_index(root,x,plan_sha,all_ids):completed.append({k:v for k,v in x.items() if k!='planSha256'})
   except (OSError,ValueError,KeyError):pass
 if len(completed)!=len(all_ids):return {'phase':'scan-semantic-batch-ready','planSha256':plan_sha,'viewCount':len(views),'status':prepare_semantic_job(job,state)}
 views=completed
 result={'kind':'scan-semantic-candidate-receipt','planSha256':digest(p.read_bytes()),'views':views,'spatialAssociation':m['spatialAssociation'],'identityVerified':False,'graphModified':False,'mapModified':False}
 out=root/'receipt.json';put(out,result)
 return {'phase':'scan-semantic-evidence-ready','receipt':str(out),'sha256':digest(out.read_bytes())}

def run_background(job,state):
 # Existing watcher launches only its own current qualified job. Geometry remains independent.
 from perception_health import age
 import segment_inference_libre as provider
 profile_path=Path(state)/'room-captures/native-semantic-resource-profile.json';report=prepare_semantic_job(job,state)
 if not profile_path.is_file():return {**report,'admission':'awaiting_measured_semantic_profile'}
 profile=read(profile_path)
 cfg=read(Path(state)/'instance-segment-provider.json')
 binding=digest(canonical({k:cfg[k] for k in ('host','port','serverPin','capability','model','semanticModel')}))
 if profile.get('providerBindingSha256')!=binding:return {**report,'admission':'awaiting_measured_semantic_profile_for_current_provider'}
 local=read(Path(state)/'perception-health.json');elapsed=age(time.time(),local.get('at'))
 realtime=(elapsed is not None and -500<=elapsed<=2500 and local.get('world',{}).get('fresh') is True and local.get('audio',{}).get('fresh') is True)
 if not realtime:return {**report,'admission':'defer_realtime_backpressure'}
 try:health=provider.worker_health(state=state)
 except (OSError,ValueError,KeyError,RuntimeError):return {**report,'admission':'awaiting_fresh_private_worker_health'}
 return automatic_semantic_tick(job,state,provider,worker_health=health,profile=profile,realtime_healthy=realtime,authorized_owner_private_route=report.get('configuredPrivatePinnedRoute') is True)

if __name__=='__main__':
 import argparse
 a=argparse.ArgumentParser();a.add_argument('--job',required=True,type=Path);a.add_argument('--state',required=True,type=Path);v=a.parse_args()
 H=Path(__file__).resolve().parents[2];sys.path.insert(0,str(H/'src/housebot/runtime'));sys.path.insert(0,str(H/'research/question-loop-stage'))
 try:
  result=run_background(v.job,v.state);p=plan(v.job)
  if p:put(p.parent/'last-background-admission.json',result)
 except (OSError,ValueError,KeyError,AssertionError,RuntimeError) as e:
  p=plan(v.job)
  if p:put(p.parent/'last-background-admission.json',{'phase':'candidate-provider-deferred','reason':type(e).__name__,'graphModified':False,'mapModified':False})
