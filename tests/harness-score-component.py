import importlib.util,json,os,sqlite3,subprocess,sys,tempfile,time,urllib.request,hashlib
from pathlib import Path
p=Path(__file__).resolve().parent;spec=importlib.util.spec_from_file_location('transaction',p.parent/'tools/workspace_release_transaction.py');t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
fixture=p/'workspace-release-fixture-process.py';key='T/messages/meters.mjs';prior=b'generated-prior-receiver';after=(p.parent/'modules/desktop/messages/meters.mjs').read_bytes();assert t.owner_names({key})==('receiver',)
with tempfile.TemporaryDirectory(prefix='score-retire-generated-') as tmp:
 root=Path(tmp).resolve();stage=root/'assembly';stage.mkdir();state=root/'state';state.mkdir();db=state/'generated.sqlite';proc={};ports={};entries={'receiver':key,'publisher':'H/research/housebot-app-stage/publisher-entry.mjs'}
 t.atomic(t.target(stage,key),prior);t.atomic(t.target(stage,entries['publisher']),b'publisher-untouched');t.atomic(stage/'assembly.json',t.encoded({'files':{key:t.digest(prior),entries['publisher']:t.digest(b'publisher-untouched')}}));manifest_before=(stage/'assembly.json').read_bytes()
 class Life:
  def inspect(self,name):
   p=proc[name];assert p.poll() is None
   with urllib.request.urlopen('http://127.0.0.1:'+str(ports[name])+'/health',timeout=2) as f:x=json.load(f)
   assert x['pid']==p.pid;return {k:x[k] for k in ('pid','version','programHash')}
  def idle(self):return not (state/'busy').exists() and all(self.inspect(n) for n in proc)
  def drain(self,name,expected):
   assert self.inspect(name)==expected;q=proc.pop(name);q.terminate();q.wait(timeout=5);ports.pop(name,None)
   # process wait is performed in the actual ordinary lifecycle; here the fixture is isolated.
  def resume(self,name,old):
   f=state/(name+'.json');f.unlink(missing_ok=True);q=subprocess.Popen([sys.executable,'-B',str(fixture),'--entry',str(t.target(stage,entries[name])),'--receipt',str(f),'--db',str(db)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0));proc[name]=q
   for _ in range(100):
    if q.poll() is not None:raise RuntimeError('Generated startup failed')
    if f.exists():ports[name]=json.loads(f.read_text())['port'];return self.inspect(name)
    time.sleep(.03)
   raise RuntimeError('Generated startup timeout')
  def ready(self,name,identity):assert self.inspect(name)==identity
 life=Life()
 try:
  for n in entries:life.resume(n,None)
  untouched=life.inspect('publisher');receipt=life.inspect('receiver');plan=root/'plan';t.prepare(stage,plan,{key:after},{'receiver':receipt});
  (state/'busy').touch()
  try:t.execute(stage,plan,life);raise AssertionError('busy must refuse')
  except ValueError:pass
  (state/'busy').unlink();assert t.target(stage,key).read_bytes()==prior and life.inspect('receiver')==receipt and life.inspect('publisher')==untouched
  t.execute(stage,plan,life);assert t.target(stage,key).read_bytes()==after and life.inspect('publisher')==untouched
  t.execute(stage,plan,life,rollback=True);assert t.target(stage,key).read_bytes()==prior and life.inspect('publisher')==untouched;assert json.loads((stage/'assembly.json').read_bytes())['files']==json.loads(manifest_before)['files']
  print('PASS exact one receiver scope, busy refusal, normal CAS activation and rollback, unrelated generated publisher unchanged')
 finally:
  for q in proc.values():
   if q.poll() is None:q.terminate();q.wait(timeout=5)
