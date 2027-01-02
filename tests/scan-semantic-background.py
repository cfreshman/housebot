import tempfile,sys,json,ast
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
MAPPING=ROOT/'modules/mapping/room-capture-index'
sys.path.insert(0,str(MAPPING))
import scan_semantic_evidence as s
sys.path.insert(0,str(ROOT/'src/housebot/runtime'))
sys.path.insert(0,str(ROOT/'modules/world/question-loop'))
import segment_inference_libre as actual
class Fixture:
 MODEL_SHA256=actual.MODEL_SHA256
 SEMANTIC_WEIGHT_SHA=actual.SEMANTIC_WEIGHT_SHA
 SEMANTIC_UPSTREAM=actual.SEMANTIC_UPSTREAM
 SEMANTIC_SOURCE_SHA=actual.SEMANTIC_SOURCE_SHA
 instances=staticmethod(actual.instances)
 def __init__(self):self.calls=[]
 def request(self,view,raw,*,state):
  assert s.digest(raw)==view['sha256'];self.calls.append(('mask',view['source']))
  row={'id':'mask-fixture','label':'chair','confidence':.8,'bboxNormalized':[0,0,.5,.5],'maskPixels':2,'maskRle':{'encoding':'row-major one-runs start,length','width':4,'height':4,'runs':[[0,2]]}}
  return {'frameWidth':4,'frameHeight':4,'instances':[row,{**row,'id':'excluded','label':'person'}]}
 def semantic_request(self,view,raw,region,labels,*,state):
  assert s.digest(raw)==view['sha256'] and labels==['chair'] and region['bounds']==[0,0,2,2];self.calls.append(('feature',view['source']))
  return {'regions':[region],'fixtureOnly':True},0
def make(job,ids):
 d=job/'calibrated-depth';d.mkdir(parents=True);rows=[]
 for i in ids:
  f=d/f'view-{i}.npz';src=s.digest(str(i).encode())
  np.savez_compressed(f,rgb=np.full((4,4,3),i%255,np.uint8),depth=np.ones((4,4),np.float32),valid=np.ones((4,4),bool),K=np.eye(3),R=np.eye(3),t=np.zeros(3),source_sha256=src)
  rows.append({'image_id':i,'sourceSha256':src,'sha256':s.digest(f.read_bytes()),'file':f.name,'valid_pixel_count':16,'total_pixel_count':16})
 frame='f'*64;ident=job.name
 s.put(job/'job.json',{'jobId':ident,'identity':{'candidateFrameSha256':frame,'captureFinishedUnixMs':1700000000000},'units':'unscaled','imageEvidence':[{'id':x['image_id'],'sha256':x['sourceSha256'],'role':'train'}for x in rows]})
 r=d/'plane-sweep-receipt.json';s.put(r,{'sourceJobId':ident,'candidateFrameSha256':frame,'reference_views':len(rows),'viewrows':rows,'captureTime':None})
 s.put(job/'status.json',{'phase':'calibrated-depth-ready','calibratedDepthReceipt':{'sha256':s.digest(r.read_bytes())}})
 return r
ast.parse((MAPPING/'sfm_watch.py').read_text(encoding='utf-8-sig'))
with tempfile.TemporaryDirectory() as t:
 root=Path(t);a=root/'one'/'job-a';b=root/'two'/'job-b';make(a,[13,37]);make(b,[89]);p=Fixture()
 assert s.run(a,root,p)['phase']=='scan-semantic-provider-awaiting-admission' and not p.calls
 assert s.prepare_semantic_job(a,root)['phase']=='awaiting-existing-semantic-provider'
 s.put(root/'instance-segment-provider.json',{'capability':'instance-segmentation','model':'LibreYOLO26n-seg','semanticModel':'ConceptGraphs-CLIP-B32','host':'remote.example'})
 assert s.prepare_semantic_job(a,root)['phase']=='awaiting-authorized-private-raster-provider'
 assert s.run_admitted_batch(a,root,p,view_ids=[13],worker_health={},profile={},raw_resident_local=False,realtime_healthy=True)['admission']=='defer_raster_residency' and not p.calls
 s.put(root/'instance-segment-provider.json',{'capability':'instance-segmentation','model':'LibreYOLO26n-seg','semanticModel':'ConceptGraphs-CLIP-B32','host':'127.0.0.1'})
 assert s.run_admitted_batch(a,root,p,view_ids=[13],worker_health={},profile={},raw_resident_local=True,realtime_healthy=True)['admission']=='awaiting_measured_semantic_profile'
 profile_path=root/'generated-profile.json';s.put(profile_path,{'fixture':True})
 profile={'maskModelSha256':p.MODEL_SHA256,'semanticModelSha256':p.SEMANTIC_WEIGHT_SHA,'ramMiB':2,'gpuMiB':0,'profileReceiptPath':str(profile_path),'profileReceiptSha256':s.digest(profile_path.read_bytes())}
 args=dict(profile=profile,raw_resident_local=True,realtime_healthy=True)
 assert s.run_admitted_batch(a,root,p,view_ids=[13],worker_health={'ram':{'availableMiB':1}},**args)['admission']=='defer_ram' and not p.calls
 assert s.next_qualified_view(a,p)==13
 one=s.run_admitted_batch(a,root,p,view_ids=[13],worker_health={'ram':{'availableMiB':3}},**args)
 assert one['phase']=='scan-semantic-batch-ready' and one['status']['completedViewReceipts']==1 and len(p.calls)==2
 assert s.next_qualified_view(a,p)==37
 s.put(root/'instance-segment-provider.json',{'capability':'instance-segmentation','model':'LibreYOLO26n-seg','semanticModel':'ConceptGraphs-CLIP-B32','host':'192.168.0.10','port':8443,'serverPin':'a'*64})
 assert s.automatic_semantic_tick(a,root,p,worker_health={'ram':{'availableMiB':3}},profile=profile,realtime_healthy=True,authorized_owner_private_route=False)['admission']=='defer_raster_residency' and len(p.calls)==2
 v=s.automatic_semantic_tick(a,root,p,worker_health={'ram':{'availableMiB':3}},profile=profile,realtime_healthy=True,authorized_owner_private_route=True);assert len(p.calls)==4 and v['phase']=='scan-semantic-evidence-ready'
 q=s.read(v['receipt']);x=q['views'][0];folder=Path(v['receipt']).parent/x['key'];surface=s.read(folder/x['features'][0]['relativeSurfaceReceipt']);assert surface['units']=='unscaled' and surface['pointCount']==2 and np.array_equal(np.load(folder/surface['artifact']),[[0.,0.,1.],[1.,0.,1.]])
 assert s.prepare_semantic_job(a,root)['phase']=='scan-semantic-evidence-ready' and s.next_qualified_view(a,p) is None
 assert s.run(a,root,p,admitted=True)==v and len(p.calls)==4
 p2=Fixture();v2=s.run(b,root,p2,admitted=True);assert len(p2.calls)==2
 assert not s.read(v['receipt'])['identityVerified'] and not s.read(v['receipt'])['graphModified'] and s.read(v['receipt'])['spatialAssociation'].startswith('deferred')
 # Re-check existing immutable receipt; tampered depth fails before model requests.
 f=a/'calibrated-depth/view-13.npz';f.write_bytes(b'tampered')
 try:s.run(a,root,p,admitted=True)
 except AssertionError:pass
 else:raise AssertionError('tampered depth admitted')
 assert len(p.calls)==4
 print(json.dumps({'fixture':'PASS','roots':2,'viewIds':[13,37,89],'maskCalls':3,'featureCalls':3,'cacheReplayCalls':0,'noAdmissionCalls':0,'tamperRejected':True,'graphModified':False,'realInference':False}))

# Exact new numeric health response contract, using generated HTTPS peer/response.
import time
from unittest.mock import patch
with tempfile.TemporaryDirectory() as t:
 root=Path(t); cert=b'generated-test-certificate'; token='generated-test-token'; (root/'token').write_text(token)
 s.put(root/'instance-segment-provider.json',{'capability':'instance-segmentation','model':'LibreYOLO26n-seg','semanticModel':'ConceptGraphs-CLIP-B32','host':'192.168.0.10','port':8443,'serverPin':s.digest(cert),'credentialFile':'token'})
 class Response:
  status=200
  def read(self):return json.dumps({'ready':True,'workerResources':{'ram':{'availableMiB':4000},'sampledUnixMs':int(time.time()*1000),'basis':'generated'}}).encode()
 class Connection:
  def __init__(self,*a,**kw):self.sock=self
  def connect(self):pass
  def getpeercert(self,**kw):return cert
  def request(self,method,path,headers):assert method=='GET' and path=='/health' and headers['Authorization']=='Bearer '+token
  def getresponse(self):return Response()
  def close(self):pass
 with patch.object(actual.http.client,'HTTPSConnection',Connection):assert actual.worker_health(state=root)['ram']['availableMiB']==4000
 print('generated private pinned numeric health fixture PASS; no network')
