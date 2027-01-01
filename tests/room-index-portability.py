"""Generated-only test of exact staged admission and routing; model algorithms deliberately not invoked."""
import ast, hashlib, json, tempfile, types, sys, uuid, wave
from pathlib import Path
from datetime import datetime,timezone
P=Path(__file__).resolve().parents[1]/'modules/mapping/room-capture-index'
sha=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
def put(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x),encoding='utf8')
def fn(file,*names):
 tree=ast.parse(file.read_text(encoding='utf-8-sig')); g=globals().copy(); g.update(os=__import__('os'))
 exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),str(file),'exec'),g);return g
b=fn(P/'beacons.py','measure','readref'); calls=[]
for name in ['scan_index','localize_scan','inertial_scan','phone_chirps','beacons']:
 sys.modules[name]=types.ModuleType(name)
sys.modules['scan_index'].run_session=lambda x: (_ for _ in ()).throw(AssertionError('fixture selection already exists'))
sys.modules['inertial_scan'].align=lambda x:{'status':'generated','views':[]}
sys.modules['inertial_scan'].compare=lambda *x:{'status':'generated-adapter'}
sys.modules['phone_chirps'].run=lambda f:{'uniqueMatches':0}
sys.modules['beacons'].measure=b['measure']
def run(model,out,transform):
 calls.append((model,transform));put(out/'camera-track.json',{'transformSha':sha(transform),'benchmark':False,'track':[{'position':None}]})
sys.modules['localize_scan'].run=run
c=fn(P/'consume.py','analyze','candidates');c['native_vio']=lambda f:None;c['read']=lambda p:json.loads(p.read_bytes())
w=fn(P/'sfm_watch.py','ready');w['read']=c['read']
with tempfile.TemporaryDirectory(prefix='generated room index ') as td:
 root=Path(td).resolve(); results=[]
 for i in range(2):
  install=root/f'install {i}';capture=install/'state'/'room-captures';sid=str(uuid.uuid4());f=capture/sid;f.mkdir(parents=True);body=b'generated-adapter-no-media';(f/'video.webm').write_bytes(body)
  put(f/'session.json',{'id':sid,'phase':'saved','format':'housebot.room-capture.v1','video':'video.webm','bytes':len(body),'sensorId':f'generated-sensor-{i}'})
  put(f/'reconstruction'/'selection.json',{'summary':{'complete':True,'sourceBytes':len(body)},'keyframes':[]})
  # These are generated scheduling receipts only; no audio body is read.
  (f/'speaker-check.jsonl').write_text(json.dumps({'origin':'speaker-hub','status':'scheduled','target':f'generated-speaker-{i}','expectedArrivalUtcMs':10000})+'\n')
  (f/'timeline.jsonl').write_text(json.dumps({'record':{'events':[['clock',0,{'t0':0,'t3':1,'boxIn':1,'boxOut':2}],['recorder-start',0]]}})+'\n')
  assert list(c['candidates'](capture))==[f]
  if i==0:
   stats=c['analyze'](f,None,None,None);assert stats=={'status':'no-reference-map'} and not calls
  else:
   model=install/'qualified bank';model.mkdir();(model/'database.db').write_bytes(b'generated');transform=install/'frame.json';put(transform,{'generated':True});stats=c['analyze'](f,model,transform,None);assert stats=={'tested':1,'provisional':0} and calls==[(model,transform)]
  ready=c['read'](f/'reconstruction'/'ready.json');assert ready['sessionHash']==sha(f/'session.json') and ready['acoustic']=='no-qualified-acoustic-reference';assert list(w['ready'](capture))==[f];assert list(c['candidates'](capture))==[]
  results.append({'root':i,'session':sid,'source':f'generated-sensor-{i}','visual':stats,'acoustic':ready['acoustic'],'sfmAdmission':True})
 print(json.dumps({'status':'PASS','results':results,'algorithmAdapters':'generated only, no actual reconstruction or physical capture'},indent=2))



