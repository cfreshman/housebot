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
        return dict(status='ok',sources=[source],sourceArtifactId=mask['artifactId'],imageArtifactId=parent['artifactId'],artifactId=artifact['artifactId'],senseRequestId=artifact['senseRequestId'],evidenceIds=artifact['evidenceIds'],model=p['model'],scores=p['scores'],featureDimensions=len(p['imageFeature']),basis=SEMANTIC_BASIS,newObservation=False,reused=reused,roundtripMs=elapsed)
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
