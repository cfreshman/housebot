"""Candidate-only scan semantic evidence; existing provider interface, no graph writes."""
import hashlib,json,os,math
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

def run(job,state,provider,*,admitted=False):
 """Caller supplies existing scheduler admission. No network call without it.
 Cache each completed mask/feature checkpoint; failures leave previous receipts intact.
 """
 p=plan(job)
 if p is None:return {'phase':'awaiting-calibrated-depth'}
 if not admitted:return {'phase':'scan-semantic-provider-awaiting-admission','plan':str(p)}
 import cv2
 m=read(p);root=p.parent;views=[]
 model=dict(maskModelSha256=provider.MODEL_SHA256,semanticModelSha256=provider.SEMANTIC_WEIGHT_SHA,semanticUpstream=provider.SEMANTIC_UPSTREAM,semanticSourceSha256=provider.SEMANTIC_SOURCE_SHA,encoder='cv2 PNG '+cv2.__version__)
 for row in m['viewrows']:
  artifact=Path(job)/'calibrated-depth'/row['file'];raw_npz=artifact.read_bytes();assert digest(raw_npz)==row['sha256']
  import io
  with np.load(io.BytesIO(raw_npz),allow_pickle=False) as z:
   rgb=z['rgb'];depth=z['depth'];valid=z['valid'];assert str(z['source_sha256'].item())==row['sourceSha256']
   assert rgb.dtype==np.uint8 and rgb.shape==(*valid.shape,3) and depth.shape==valid.shape
   assert int(valid.sum())==row['valid_pixel_count'] and valid.size==row['total_pixel_count']
   assert np.isfinite(depth[valid]).all() and (depth[valid]>0).all()
   for name,shape in [('K',(3,3)),('R',(3,3)),('t',(3,))]:assert z[name].shape==shape and np.isfinite(z[name]).all()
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
   feature_receipts.append({'file':fp.name,'sha256':digest(fp.read_bytes())})
  views.append({'viewId':row['image_id'],'key':key,'maskReceiptSha256':digest(mp.read_bytes()),'features':feature_receipts})
 result={'kind':'scan-semantic-candidate-receipt','planSha256':digest(p.read_bytes()),'views':views,'spatialAssociation':m['spatialAssociation'],'identityVerified':False,'graphModified':False,'mapModified':False}
 out=root/'receipt.json';put(out,result)
 return {'phase':'scan-semantic-evidence-ready','receipt':str(out),'sha256':digest(out.read_bytes())}
