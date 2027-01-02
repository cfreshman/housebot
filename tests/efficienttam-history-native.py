from pathlib import Path
from datetime import datetime,timezone,timedelta
import hashlib,tempfile,json,sys,time
import numpy as np
from PIL import Image
import sensory_workspace as sw
from mask_geometry import encode_mask
from history_sensor import execute
from object_mask_history import plan
from efficienttam_native_clip import validate
import argparse
parser=argparse.ArgumentParser();parser.add_argument('--upstream',type=Path,required=True);parser.add_argument('--runtime',type=Path,required=True);args=parser.parse_args()
root=Path(__file__).resolve().parent
p=sorted((args.upstream/'notebooks/videos/bedroom').glob('*.jpg'))[:3]
source='camera-neutral'
with tempfile.TemporaryDirectory() as d:
    state=Path(d)
    (state/'efficienttam-provider.json').write_text(json.dumps(dict(python=sys.executable,device='cpu',runtimeRoot=str(args.runtime.resolve()))))
    t=datetime.now(timezone.utc)-timedelta(seconds=5)
    ims=[];views=[];ids=[];raws=[]
    with sw.connection(state,True) as c:
        for i,f in enumerate(p):
            raw=f.read_bytes();w,h=Image.open(f).size
            ts=(t+timedelta(seconds=i*.2)).isoformat()
            v=dict(source=source,observedAt=ts,sha256=hashlib.sha256(raw).hexdigest(),width=w,height=h,clock=dict(transportEpoch='a',decoderEpoch='b',sourceTimebaseNumerator=1,sourceTimebaseDenominator=5,sourcePts=i))
            req=sw.envelope('neutral-image',sw._sha(['image',i]),[source],ts)
            sw.keep(c,v,raw)
            im=sw.add(c,req,'image',i,dict(view=v),source=source,observed_at=ts)
            ims.append(im);views.append(v);raws.append(raw)
        v=views[0];w,h=v['width'],v['height']
        yy,xx=np.ogrid[:h,:w]
        bitmap=((xx-200)**2/(22**2)+(yy-300)**2/(24**2))<1
        req=sw.envelope('neutral-mask',sw._sha(['seed']),[source],v['observedAt'])
        seed=sw.add(c,req,'mask',0,dict(view=v,mask=encode_mask(bitmap)),source=source,parents=[ims[0]['artifactId']],label='public-fixture-object')
        interval=dict(startAt=views[0]['observedAt'],endAt=views[-1]['observedAt'])
        req=sw.envelope('neutral-video',sw._sha(['video']),[source],views[-1]['observedAt'],interval=interval)
        vid=sw.add(c,req,'video',0,{},source=source,parents=[i['artifactId'] for i in ims],interval=interval)
        # Existing ByteTrack-style exact evidence with same seed and later mask.
        comp=sw.add(c,req,'mask',1,dict(view=views[1],mask=encode_mask(bitmap)),source=source,parents=[ims[1]['artifactId']])
        sw.add(c,req,'object-track-hypotheses','bytetrack',dict(sourceVideoArtifactId=vid['artifactId'],tracks=[dict(trackId='0:1',observations=[dict(maskArtifactId=seed['artifactId'],imageArtifactId=ims[0]['artifactId']),dict(maskArtifactId=comp['artifactId'],imageArtifactId=ims[1]['artifactId'])])]) ,source=source,parents=[vid['artifactId'],seed['artifactId'],comp['artifactId']])
    args=dict(kind='object-mask-propagation',artifactId=vid['artifactId'],exampleArtifactId=seed['artifactId'])
    out=execute(state,None,args,[source],store=state)
    assert out['status']=='ok' and len(out['frames'])==3 and out['newObservation']==False
    assert out['frames'][1]['existingDetectorComparison']['detectorMaskArtifactId']==comp['artifactId']
    assert out['frames'][2]['existingDetectorComparison'] is None
    assert execute(state,None,args,[source],store=state)['reused']
    try:execute(state,None,args,['another-camera'],store=state)
    except ValueError: pass
    else:raise AssertionError('cross-source access accepted')
    broken=dict(seed);broken['source']='other'
    try:plan(vid,broken,ims)
    except ValueError:pass
    else:raise AssertionError('cross-source seed accepted')
    bad=dict(views[1]);bad['clock']=dict(bad['clock'],decoderEpoch='new')
    epoch_changed=[ims[0],dict(ims[1],payload=dict(view=bad))]
    try:plan(vid,seed,epoch_changed)
    except ValueError:pass
    else:raise AssertionError('cross-epoch propagation accepted')
    item=sw.read_item(state,out['artifactId'],allowed_sources=[source]);assert item['kind']=='object-mask-propagation'
    print(json.dumps(dict(status='pass',frames=len(out['frames']),maskPixels=[r['visiblePixels'] for r in out['frames']],elapsedMs=[r['elapsedMs'] for r in out['frames']],cache=True,exactComparison=True,unchangedSourceGuard=True,privateData=False,model=out['model']),indent=2))
