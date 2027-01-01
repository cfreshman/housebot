"""TypeSafe transport for the existing Housebot System One decision contract.
Selection, geometry, timestamps, receipts and knowledge remain in the common adapter.
"""
import base64,hashlib,io,json,math,re,sys,urllib.request,urllib.error,uuid
from pathlib import Path
from PIL import Image
from question_evidence import canonical
ROOT=Path(__file__).resolve().parent
def _key():
    sys.path.insert(0,str(ROOT/'cloud-jev'))
    from cloud_jev_adapter import key
    return key()
def _asset(uri):
    m=re.fullmatch(r'data:image/(jpeg|jpg|png|webp);base64,([A-Za-z0-9+/=]+)',uri)
    if not m:raise ValueError('invalid selected image')
    raw=base64.b64decode(m[2],validate=True)
    source=Image.open(io.BytesIO(raw));w,h=source.size;pw,ph=w,h;padx=pady=0
    sent=raw;fmt=m[1].replace('jpeg','jpg')
    if min(w,h)<304:
        scale=min(304/min(w,h),1536/max(w,h));nw,nh=max(1,round(w*scale)),max(1,round(h*scale))
        pw,ph=max(304,nw),max(304,nh);padx,pady=(pw-nw)//2,(ph-nh)//2
        canvas=Image.new('RGB',(pw,ph),(114,114,114));canvas.paste(source.convert('RGB').resize((nw,nh),Image.Resampling.LANCZOS),(padx,pady))
        buf=io.BytesIO();canvas.save(buf,'JPEG',quality=90);sent=buf.getvalue();fmt='jpg'
    else:nw,nh=w,h
    return {'type':'image','format':fmt,'data_base64':base64.b64encode(sent).decode()}, {'originalSha256':hashlib.sha256(raw).hexdigest(),'sentSha256':hashlib.sha256(sent).hexdigest(),'originalSize':[w,h],'sentSize':[pw,ph],'scaledSize':[nw,nh],'padXY':[padx,pady]}
def _box(answer,transform):
    if answer.get('type')!='box' or answer.get('confidence') is None:raise ValueError('Jev box confidence unavailable')
    box=answer['box'];pw,ph=transform['sentSize'];nw,nh=transform['scaledSize'];px,py=transform['padXY']
    x1=(float(box['left'])*pw-px)/nw;x2=(float(box['right'])*pw-px)/nw
    y1=(float(box['top'])*ph-py)/nh;y2=(float(box['bottom'])*ph-py)/nh
    if not all(math.isfinite(v)for v in (x1,x2,y1,y2)) or x1>x2 or y1>y2 or x2<=0 or x1>=1 or y2<=0 or y1>=1:raise ValueError('Jev box outside selected observation')
    clip=lambda v:max(0.,min(1.,v))
    return {'type':'bbox','bbox':dict(zip(('x1','y1','x2','y2'),map(clip,(x1,y1,x2,y2)))),'image':0,'coordinate_format':'normalized_xyxy','confidence':answer['confidence'],'confidence_type':'typesafe-box-confidence'}
def decide_cloud(body,model):
    """A single authorized existing provider request; no data lookup or world mutation here."""
    state=body['state'];files=body.get('files') or body.get('images') or []
    videos=body.get('videos') or []; question_map=dict(body['questions'])
    if videos:raise ValueError('Jev does not accept native video assets; choose explicit still images or text')
    assets={};inputs=[];transforms=[]
    for i,uri in enumerate(files):
        token='image_'+uuid.uuid4().hex;asset,receipt=_asset(uri);assets[token]=asset
        inputs.append({'index':i,'image':token})
        transforms.append(receipt)
    if files:
        if isinstance(state,str) and state.count('<image>')==len(files):
            for asset in inputs:state=state.replace('<image>',asset['image'],1)
        else:state={'context':state,'ordered_images':inputs}
    questions={}
    for ident,q in question_map.items():
        kind=q['type']
        if kind=='bbox':
            if len(files)!=1 or videos:raise ValueError('one exact selected still required for a Box')
            questions[ident]={'type':'box','instructions':q['instructions']}
        elif kind=='temporal_grounding':
            raise ValueError('native temporal grounding is not supported by Jev')
        else:
            if kind not in ('choice','noul','score'):raise ValueError('unsupported typed primitive')
            questions[ident]={k:q[k]for k in ('type','instructions','criteria')if k in q}
    payload={'model':model,'state':state,'questions':questions,**({'assets':assets} if assets else {})}
    headers={'Authorization':'Bearer '+_key(),'Content-Type':'application/json',**({'TypeSafe-Danger-Zone-Images':'true'} if assets else {})}
    req=urllib.request.Request('https://api.typesafe.ai/v1/systemone',data=canonical(payload).encode(),headers=headers,method='POST')
    try:
        with urllib.request.urlopen(req,timeout=60) as f:response=json.load(f)
    except urllib.error.HTTPError as e:raise RuntimeError('TypeSafe HTTP '+str(e.code))from None
    if not isinstance(response.get('model'),str)or set(response.get('answers',{}))!=set(questions):raise ValueError('incomplete typed Jev response')
    answers={}
    for ident,q in question_map.items():
        a=response['answers'][ident];kind=q['type']
        if kind=='bbox':answers[ident]=_box(a,transforms[0])
        else:answers[ident]=a
    return {'answers':answers,'model':response['model'],'usage':response['usage'],'providerModel':'TypeSafe/'+response['model'],'providerInput':{'assets':transforms}}
