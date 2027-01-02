"""Official local M1 generic instance mask model over existing private segment transport."""
import base64,hashlib,http.client,json,ssl,time,ipaddress
from pathlib import Path
import numpy as np
MODEL_ID='LibreYOLO/LibreYOLO26n-seg'
MODEL_SHA256='24fa819b61448c5f662b395bbe45c8e187d3429caba8e4f25b7b2fede06fc9dd'

def request(view,raw,*,state,model='LibreYOLO26n-seg',confidence=.25):
    sha=hashlib.sha256(raw).hexdigest()
    if sha!=view['sha256']:raise ValueError('image evidence mismatch')
    src=view['source'];stamp=view['observedAt'];version=stamp+':'+sha
    body=dict(source=src,frameTimestamp=stamp,frameVersion=version,image=base64.b64encode(raw).decode(),minConfidence=confidence,excludePerson=True,includeMaskRle=True)
    if model:body['model']=model
    # Same existing certificate pin and owner-local credential as the established M1 vision path.
    config=json.loads((Path(state)/'instance-segment-provider.json').read_text(encoding='utf-8-sig'))
    if config.get('capability')!='instance-segmentation' or config.get('model')!='LibreYOLO26n-seg':raise ValueError('configured model capability mismatch')
    host,port,pin=config['host'],config['port'],config['serverPin'].upper()
    if not ipaddress.ip_address(host).is_private or type(port)is not int or not 1<=port<=65535 or len(pin)!=64:raise ValueError('private pinned endpoint required')
    key=(Path(state)/config['credentialFile']).read_text().strip()
    c=http.client.HTTPSConnection(host,port,context=ssl._create_unverified_context(),timeout=38);t=time.perf_counter()
    try:
        c.connect()
        if hashlib.sha256(c.sock.getpeercert(binary_form=True)).hexdigest().upper()!=pin:raise RuntimeError('M1 vision certificate mismatch')
        c.request('POST','/v1/segment',json.dumps(body,separators=(',',':')).encode(),{'Authorization':'Bearer '+key,'Content-Type':'application/json'});r=c.getresponse();data=json.loads(r.read())
        if r.status!=200:raise RuntimeError('private segment HTTP '+str(r.status))
    finally:c.close()
    if data.get('frameVersion')!=version or data.get('frameSha256')!=sha or data.get('source')!=src or data.get('frameTimestamp')!=stamp:raise ValueError('segment response does not identify exact input')
    if (model and data.get('model')!=model) or (model=='LibreYOLO26n-seg' and data.get('modelSha256')!=MODEL_SHA256):raise ValueError('segment model mismatch')
    data['roundtripMs']=round((time.perf_counter()-t)*1000,2);return data

def worker_health(*,state):
    """Existing private authenticated provider health; no raster or credentials returned."""
    config=json.loads((Path(state)/'instance-segment-provider.json').read_text(encoding='utf-8-sig'))
    if config.get('capability')!='instance-segmentation' or config.get('model')!='LibreYOLO26n-seg' or config.get('semanticModel')!=SEMANTIC_MODEL:raise ValueError('configured capability mismatch')
    host,port,pin=config['host'],config['port'],config['serverPin'].upper()
    if not ipaddress.ip_address(host).is_private or type(port)is not int or not 1<=port<=65535 or len(pin)!=64:raise ValueError('private pinned endpoint required')
    key=(Path(state)/config['credentialFile']).read_text().strip()
    c=http.client.HTTPSConnection(host,port,context=ssl._create_unverified_context(),timeout=5)
    started=time.time()
    try:
        c.connect()
        if hashlib.sha256(c.sock.getpeercert(binary_form=True)).hexdigest().upper()!=pin:raise RuntimeError('private vision certificate mismatch')
        c.request('GET','/health',headers={'Authorization':'Bearer '+key});r=c.getresponse();data=json.loads(r.read())
        if r.status!=200 or data.get('ready') is not True:raise RuntimeError('private provider not ready')
    finally:c.close()
    sample=data.get('workerResources',{});available=sample.get('ram',{}).get('availableMiB');at=sample.get('sampledUnixMs')
    # The direct response is a new invocation; provider clock and local clock must agree to one request roundtrip plus usual clock tolerance.
    if type(at)is not int or not (started-5<=at/1000<=time.time()+5) or type(available)is not int or available<0:raise ValueError('fresh measured worker memory unavailable')
    return {'ram':{'availableMiB':available},'sampledUnixMs':at,'basis':sample.get('basis')}

def instances(data):
    h,w=data['frameHeight'],data['frameWidth'];out=[]
    for row in data['instances']:
        if row['label']=='person':continue
        a=row['maskRle'];m=np.zeros(h*w,dtype=np.bool_);cursor=0
        if a['encoding']!='row-major one-runs start,length' or a['width']!=w or a['height']!=h:raise ValueError('source raster mismatch')
        for start,length in a['runs']:
            if type(start)is not int or type(length)is not int or start<cursor or length<=0 or start+length>len(m):raise ValueError('invalid model mask runs')
            m[start:start+length]=True;cursor=start+length
        if int(m.sum())!=row['maskPixels']:raise ValueError('model mask accounting mismatch')
        out.append(dict(label=row['label'],confidence=float(row['confidence']),mask=m.reshape(h,w)))
    return out

SEMANTIC_MODEL='ConceptGraphs-CLIP-B32'
SEMANTIC_WEIGHT_SHA='40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af'
SEMANTIC_UPSTREAM='93277a02bd89171f8121e84203121cf7af9ebb5d'
SEMANTIC_SOURCE_SHA='d11de07c9247feb6c8183c70bc7c5d890c2abfe140225a33708dd785a19d4d71'
SEMANTIC_BASIS='Released ConceptGraphs batched padded detected-box image feature extraction with official OpenAI CLIP ViT-B/32. The released function includes 20 pixels of surrounding context. Cosine similarity is not a probability, object identity, foreground-only mask embedding, or 3D geometry.'

def semantic_request(view,raw,region,labels,*,state):
    sha=hashlib.sha256(raw).hexdigest()
    if sha!=view['sha256']:raise ValueError('image evidence mismatch')
    src=view['source'];stamp=view['observedAt'];version=stamp+':'+sha
    config=json.loads((Path(state)/'instance-segment-provider.json').read_text(encoding='utf-8-sig'))
    if config.get('semanticModel')!=SEMANTIC_MODEL:raise ValueError('configured semantic model unavailable')
    host,port,pin=config['host'],config['port'],config['serverPin'].upper()
    if not ipaddress.ip_address(host).is_private or type(port)is not int or not 1<=port<=65535 or len(pin)!=64:raise ValueError('private pinned endpoint required')
    key=(Path(state)/config['credentialFile']).read_text().strip()
    base=dict(model=SEMANTIC_MODEL,source=src,frameTimestamp=stamp,frameVersion=version)
    def post(fields):
        c=http.client.HTTPSConnection(host,port,context=ssl._create_unverified_context(),timeout=12)
        try:
            c.connect()
            if hashlib.sha256(c.sock.getpeercert(binary_form=True)).hexdigest().upper()!=pin:raise RuntimeError('private vision certificate mismatch')
            c.request('POST','/v1/segment',json.dumps({**base,**fields},separators=(',',':')).encode(),{'Authorization':'Bearer '+key,'Content-Type':'application/json'})
            r=c.getresponse();data=json.loads(r.read())
            if r.status!=200:raise RuntimeError('private semantic HTTP '+str(r.status))
            return data
        finally:c.close()
    t=time.perf_counter()
    job=post(dict(featureAction='start',image=base64.b64encode(raw).decode(),regions=[region],labels=labels))
    job_id=job.get('id')
    if not job_id:raise RuntimeError('semantic worker unavailable: '+str(job.get('state','unknown')))
    while True:
        if job.get('id')!=job_id or job.get('source')!=src or job.get('frameVersion')!=version or job.get('frameSha256')!=sha:raise ValueError('semantic job evidence mismatch')
        if job['state']=='complete':break
        if job['state']!='running' or time.perf_counter()-t>55:raise RuntimeError('semantic worker incomplete: '+str(job['state']))
        time.sleep(.25)
        job=post(dict(featureAction='result',image='',jobId=job_id))
    data=job['result']
    expected=dict(source=src,frameVersion=version,frameTimestamp=stamp,frameSha256=sha,frameWidth=view['width'],frameHeight=view['height'],model='OpenAI CLIP ViT-B/32',modelSha256=SEMANTIC_WEIGHT_SHA,method='ConceptGraphs compute_clip_features_batched',upstreamCommit=SEMANTIC_UPSTREAM,upstreamSourceSha256=SEMANTIC_SOURCE_SHA)
    if any(data.get(k)!=v for k,v in expected.items()):raise ValueError('semantic result provenance mismatch')
    if len(data['regions'])!=1:raise ValueError('semantic result region count')
    row=data['regions'][0]
    if any(row.get(k)!=v for k,v in region.items()):raise ValueError('semantic region mismatch')
    for name in ('imageFeature','detectorLabelFeature'):
        f=np.asarray(row[name],dtype=np.float64)
        if f.shape!=(512,) or not np.isfinite(f).all() or not np.isclose(np.linalg.norm(f),1,rtol=1e-5):raise ValueError('invalid semantic feature')
    if [x['label'] for x in row['scores']]!=labels or any(not np.isfinite(x['cosine']) or abs(x['cosine'])>1+1e-6 for x in row['scores']):raise ValueError('invalid semantic similarity')
    return data,round((time.perf_counter()-t)*1000,2)

def semantic_features(state,db,store,args,allowed):
    import sensory_workspace as sw
    from mask_geometry import decode_mask
    mask=sw.read_item(store,args['artifactId'],allowed_sources=allowed,known_at=args.get('knownAt'))
    if mask.get('kind')!='mask' or mask.get('geometryType')!='mask2d' or not mask.get('label') or mask['label']=='person':raise ValueError('select one generic object mask artifact')
    source=mask['source'];sw._scope([source],allowed)
    labels=args.get('semanticLabels') or [mask['label']]
    if not isinstance(labels,list) or not all(isinstance(x,str) and x.strip() for x in labels):raise ValueError('label text list required')
    labels=list(dict.fromkeys(labels))
    parent=sw.read_item(store,mask['derivedFrom'][0],allowed_sources=allowed,known_at=args.get('knownAt'))
    if parent['kind']!='image' or parent['source']!=source:raise ValueError('source image evidence mismatch')
    if mask['payload']['view']['sha256']!=parent['payload']['view']['sha256']:raise ValueError('mask/source image digest mismatch')
    sha=mask['payload']['mask']['sha256']
    if sha!=mask['maskSha256']:raise ValueError('mask digest mismatch')
    rid=sw._sha(['conceptgraphs-semantic-mask-v1',mask['artifactId'],parent['artifactId'],sha,SEMANTIC_UPSTREAM,SEMANTIC_WEIGHT_SHA,labels])
    def summarize(artifact,reused,elapsed=0):
        p=artifact['payload']
        out=dict(status='ok',sources=[source],sourceArtifactId=mask['artifactId'],imageArtifactId=parent['artifactId'],artifactId=artifact['artifactId'],senseRequestId=artifact['senseRequestId'],evidenceIds=artifact['evidenceIds'],model=p['model'],scores=p['scores'],featureDimensions=len(p['imageFeature']),basis=SEMANTIC_BASIS,newObservation=False,reused=reused,roundtripMs=elapsed)
        associations=native_visual_association_refs(store,artifact['artifactId'],allowed,args.get('asof'),args.get('knownAt'))
        if associations:out['associationEvidence']=associations
        return out
    with sw.connection(store) as c:
        existing=c.execute("select id from artifacts where json_extract(doc,'$.senseRequestId')=? and json_extract(doc,'$.kind')='semantic-mask-features' limit 1",(rid,)).fetchone()
        if existing:
            artifact=sw._artifact(c,existing[0],allowed)
        else:
            bitmap=decode_mask(mask['payload']['mask'])
            view,raw=sw._load(c,parent,allowed,state=state)
    if existing:
        if db:sw._new_evidence(db,store,[artifact],allowed)
        return summarize(artifact,True)
    if bitmap.shape!=(view['height'],view['width']):raise ValueError('mask/source raster mismatch')
    left,top,right,bottom=sw.sensor_view(view)['bounds']
    b=mask['bounds'];rect=[b[0]-left,b[1]-top,b[2]-left,b[3]-top]
    region=dict(maskArtifactId=mask['artifactId'],bounds=rect,label=mask['label'])
    result,elapsed=semantic_request(view,raw,region,labels,state=state)
    row=result['regions'][0]
    payload=dict(sourceMaskArtifactId=mask['artifactId'],sourceImageArtifactId=parent['artifactId'],sourceMaskSha256=sha,sourceImageSha256=view['sha256'],sourceBounds=b,sourceRasterSize=[view['width'],view['height']],model={k:result[k]for k in ('model','modelSha256','method','upstreamCommit','upstreamSourceSha256')},imageFeature=row['imageFeature'],detectorLabelFeature=row['detectorLabelFeature'],scores=row['scores'],loadMs=result['loadMs'],inferenceMs=result['inferenceMs'],basis=SEMANTIC_BASIS)
    req=sw.envelope('semantic-mask-features',rid,[source],mask['observedAt'])
    with sw.connection(store,True) as c:
        artifact=sw.add(c,req,'semantic-mask-features','conceptgraphs-clip',payload,source=source,parents=[mask['artifactId'],parent['artifactId']],observed_at=mask['observedAt'],basis=SEMANTIC_BASIS)
        req['observations']=[sw.compact(artifact)];req['evidenceIds']=artifact['evidenceIds'];sw.finish(c,req,SEMANTIC_BASIS)
    if db:sw._new_evidence(db,store,[artifact],allowed)
    return summarize(artifact,False,elapsed)


# Native evidence-only association receipt. No graph identity, positional authority,
# extra inference or score threshold. Source is the released mapping.py function.
CONCEPTGRAPHS_MAPPING_SHA='30be9f67f6237326240ffe8bd31c27a6ca431d6b35c5cf7d444c62fdb9d266ed'
CONCEPTGRAPHS_ASSOC_KIND='native-conceptgraphs-visual-association'

def native_visual_association_refs(state,feature_id,allowed,asof=None,known_at=None):
    import sensory_workspace as sw
    refs=[]
    with sw.connection(state) as c:
        rows=c.execute("select a.id from artifacts a where json_extract(a.doc,'$.kind')=? and exists (select 1 from json_each(json_extract(a.doc,'$.payload.featureOrder')) j where json_extract(j.value,'$.featureArtifactId')=?)",(CONCEPTGRAPHS_ASSOC_KIND,feature_id))
        for row in rows:
            try:item=sw._artifact(c,row[0],allowed,asof,known_at)
            except (ValueError,KeyError,TypeError):continue
            refs.append(dict(artifactId=item['artifactId'],senseRequestId=item['senseRequestId'],evidenceIds=item['evidenceIds'],readWith={'tool':'sense_reference','args':{'artifactId':item['artifactId']}},identityVerified=False,spatialSimilarity=None))
    return refs

def import_native_visual_association(state,db,input_path,receipt_path,expected_receipt_sha,allowed):
    """Import an exact released native comparison output as derived sensory evidence.
    The authorized caller provides the expected completion digest, not a score or identity.
    Existing source scope, original records and evidence hashes are verified again here.
    """
    import sensory_workspace as sw
    raw=Path(input_path).read_bytes(); result_raw=Path(receipt_path).read_bytes()
    sha=hashlib.sha256(result_raw).hexdigest(); result=json.loads(result_raw); input_doc=json.loads(raw)
    if sha!=expected_receipt_sha or result.get('inputSha256')!=hashlib.sha256(raw).hexdigest():raise ValueError('native receipt/input checksum mismatch')
    if input_doc.get('kind')!='generic-derived-feature-association-input' or result.get('kind')!='native-conceptgraphs-visual-association-evidence' or input_doc.get('upstreamCommit')!=SEMANTIC_UPSTREAM or result.get('upstreamCommit')!=SEMANTIC_UPSTREAM or result.get('sourceSha256')!=CONCEPTGRAPHS_MAPPING_SHA or result.get('method')!='compute_visual_similarities' or input_doc.get('modelWeightSha256')!=SEMANTIC_WEIGHT_SHA or result.get('modelWeightSha256')!=SEMANTIC_WEIGHT_SHA or not isinstance(result.get('nativeTorchVersion'),str):raise ValueError('unverified native ConceptGraphs provenance')
    if result.get('identityVerified') is not False or result.get('graphModified') is not False or result.get('spatialSimilarity') is not None:raise ValueError('this receipt contains visual scores only')
    records=input_doc['rows']; order=[{k:v for k,v in x.items() if k!='imageFeature'} for x in records]
    if not records or order!=result.get('featureOrder') or len({x['featureArtifactId'] for x in order})!=len(records):raise ValueError('native result order mismatch')
    matrix=np.asarray(result['visualCosine'],dtype=np.float64); n=len(records)
    if matrix.shape!=(n,n) or not np.isfinite(matrix).all() or (np.abs(matrix)>1.000001).any() or not np.allclose(matrix,matrix.T,atol=1e-6) or not np.allclose(np.diag(matrix),1,atol=1e-6):raise ValueError('invalid native visual similarity matrix')
    parents=[]; sources=[]; observed=[]
    with sw.connection(state) as c:
        for row in records:
            if set(row)!= {'maskArtifactId','featureArtifactId','featureDocumentSha256','sourceImageSha256','sourceMaskSha256','imageFeature'}:raise ValueError('unexpected feature input fields')
            f=sw._artifact(c,row['featureArtifactId'],allowed); m=sw._artifact(c,row['maskArtifactId'],allowed)
            exact=c.execute('select doc from artifacts where id=?',(f['artifactId'],)).fetchone()
            if not exact or hashlib.sha256(exact[0].encode()).hexdigest()!=row['featureDocumentSha256']:raise ValueError('source feature document mismatch')
            p=f['payload']
            if f['kind']!='semantic-mask-features' or m['kind']!='mask' or not m.get('label') or m['label']=='person' or m['source']!=f['source'] or p['sourceMaskArtifactId']!=m['artifactId'] or p['sourceImageSha256']!=row['sourceImageSha256'] or p['sourceMaskSha256']!=row['sourceMaskSha256'] or p['imageFeature']!=row['imageFeature'] or p['model']['modelSha256']!=SEMANTIC_WEIGHT_SHA:raise ValueError('original feature/mask mismatch')
            v=np.asarray(row['imageFeature']);
            if v.shape!=(512,) or not np.isfinite(v).all() or not np.isclose(np.linalg.norm(v),1,rtol=1e-5):raise ValueError('invalid original vector')
            parents.append(f['artifactId']);sources.extend(f['sources']);observed.append(f['observedAt'])
    sources=sorted(set(sources));sw._scope(sources,allowed)
    # The result describes the original observations, not the import time.
    start=min(observed,key=sw.stamp);end=max(observed,key=sw.stamp);interval={'startAt':start,'endAt':end}
    summary=dict(nativeMethod=result['method'],upstreamCommit=SEMANTIC_UPSTREAM,sourceSha256=CONCEPTGRAPHS_MAPPING_SHA,modelWeightSha256=SEMANTIC_WEIGHT_SHA,nativeTorchVersion=result['nativeTorchVersion'],featureOrder=order,visualCosine=result['visualCosine'],spatialSimilarity=None,identityVerified=False,graphModified=False,nativeReceiptSha256=sha,inputSha256=result['inputSha256'],basis='Native visual comparison only. No object depth, persistent identity or canonical location is established by the score.')
    rid=sw._sha([CONCEPTGRAPHS_ASSOC_KIND,result['inputSha256'],CONCEPTGRAPHS_MAPPING_SHA])
    with sw.connection(state,True) as c:
        prior=c.execute("select id from artifacts where json_extract(doc,'$.kind')=? and json_extract(doc,'$.senseRequestId')=?",(CONCEPTGRAPHS_ASSOC_KIND,rid)).fetchone()
        if prior:
            item=sw._artifact(c,prior[0],allowed)
            old=item['payload']; comparable=lambda x:{k:v for k,v in x.items()if k!='nativeReceiptSha256'}
            if comparable(old)!=comparable(summary):raise ValueError('existing native association evidence differs')
        else:
            req=sw.envelope(CONCEPTGRAPHS_ASSOC_KIND,rid,sources,end,interval=interval)
            item=sw.add(c,req,CONCEPTGRAPHS_ASSOC_KIND,'native-conceptgraphs',summary,sources=sources,observed_at=end,interval=interval,parents=parents,basis=summary['basis'],associationSummary=summary)
            req['observations']=[sw.compact(item)];req['evidenceIds']=item['evidenceIds'];sw.finish(c,req,summary['basis'])
    if db:sw._new_evidence(db,state,[item],allowed)
    return dict(status='ok',artifactId=item['artifactId'],senseRequestId=item['senseRequestId'],evidenceIds=item['evidenceIds'],sources=sources,reused=bool(prior),identityVerified=False,graphModified=False)
