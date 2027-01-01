import sys,tempfile,json,time,datetime,hashlib,io,importlib.util
from pathlib import Path
from PIL import Image
if len(sys.argv)!=2:raise SystemExit('Use: python -B tests/selected-camera-freshness.py <neutral-assembly>')
runtime=Path(sys.argv[1]).resolve()/'housebot/research/question-loop-stage';sys.path.insert(0,str(runtime))
import ask_decision_adapter as a
root=Path(tempfile.mkdtemp(prefix='neutral-selected-camera-'));(root/'segmentation-input').mkdir()
def stamp(t):return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat()
src='fixture-native';browser='browser-aaaaaaaaaaaaaaaaaaaaaaaa';now=time.time()
buf=io.BytesIO();Image.new('RGB',(12,12),(30,70,100)).save(buf,format='JPEG');raw=buf.getvalue()
(root/'segmentation-input'/f'{src}.jpg').write_bytes(raw)
(root/'segmentation-input'/f'{src}.json').write_text(json.dumps({'sha256':hashlib.sha256(raw).hexdigest(),'observedAt':stamp(now),'source':src,'input':'unannotated native-frame snapshot','width':12,'height':12,'captureClock':{}}))
(root/'browser-sensors.json').write_text(json.dumps({'sources':[{'id':browser,'kind':'camera','transport':'paired-browser-e2e','sampledImage':{'observedAt':stamp(now-3.25)}}]}))
q=[{'id':'q','subject':'generated','attribute':'visible','instructions':'Neutral fixture','type':'noul'}]
cfg=dict(state=root,provider='typesafe-cloud',port=0,model='generated-no-provider',db=None,decide=lambda *args: (_ for _ in ()).throw(AssertionError('provider called')),preflight=True,authorized_sources=[src,browser])
diag={};result=a.ask_selected({'images':[{'source':src},{'source':browser}],'questions':q},diagnostics=diag,**cfg); assert result['status']=='unavailable' and result['selectedImageUnavailable']['source']==browser and result['selectedImageUnavailable']['latestReceiptAgeSeconds']>=3, result
assert diag['requestedSources']==[src,browser] and diag['failingSource']==browser
one=a.ask_selected({'images':[{'source':src}],'questions':q},diagnostics={},**cfg);assert one['status']=='preflight-ok' and one['modelCalls']==0
try:a.ask_selected({'images':[{'source':'unauthorized'}],'questions':q},diagnostics={},**cfg);raise AssertionError('scope not checked')
except ValueError as e:assert str(e)=='source'
print(json.dumps({'pass':True,'failure':result,'nativeSuccess':one['status'],'diagnostics':{k:diag[k] for k in ['requestedSources','failingSource','requestedViews','latestReceiptAgeSeconds']}}))
