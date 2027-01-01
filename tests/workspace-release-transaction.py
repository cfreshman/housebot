import importlib.util,json,os,sqlite3,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path
r=Path(__file__).parent
spec=importlib.util.spec_from_file_location('transaction',r.parent/'tools/workspace_release_transaction.py');t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
with tempfile.TemporaryDirectory(prefix='hb-workspace-release-') as temp:
 root=Path(temp);stage=root/'assembly';stage.mkdir();state=root/'state';state.mkdir();db=state/'generated.sqlite';processes={};receipts={}
 entries={'receiver':'T/server.mjs','publisher':'H/research/housebot-app-stage/publisher-entry.mjs'}
 prior={k:('old-'+k).encode() for k in t.SCOPE if k in entries.values() or not any(x in k for x in ('owner-device','owner-grant','conversation-principal','receiver-transaction','harness-owner-provider','incumbent-workspace','merge-workspace'))}
 for k,b in prior.items():t.atomic(t.target(stage,k),b)
 t.atomic(stage/'assembly.json',t.encoded({'files':{k:t.digest(v) for k,v in prior.items()}}))
 class Lifecycle:
  def inspect(self,name):
   p=processes[name];assert p.poll() is None
   with urllib.request.urlopen('http://127.0.0.1:'+str(receipts[name])+'/health',timeout=2) as f:x=json.load(f)
   assert x['pid']==p.pid;return {k:x[k] for k in ('pid','version','programHash')}
  def idle(self):return not (state/'busy').exists() and all(self.inspect(x) for x in processes)
  def drain(self,name,expected):
   assert self.inspect(name)==expected;p=processes.pop(name);p.terminate();p.wait(timeout=5);receipts.pop(name,None)
  def resume(self,name,old):
   file=state/(name+'.json');file.unlink(missing_ok=True)
   p=subprocess.Popen([sys.executable,'-B',str(r/'workspace-release-fixture-process.py'),'--entry',str(t.target(stage,entries[name])),'--receipt',str(file),'--db',str(db)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
   processes[name]=p
   try:
    for _ in range(100):
     if p.poll() is not None:raise RuntimeError('Generated startup failed')
     if file.exists():
      receipts[name]=json.loads(file.read_text())['port'];return self.inspect(name)
     time.sleep(.025)
    raise RuntimeError('Generated startup timeout')
   except BaseException:
    if p.poll() is None:p.terminate();p.wait(timeout=5)
    processes.pop(name,None);receipts.pop(name,None);raise
  def ready(self,name,identity):assert self.inspect(name)==identity
 life=Lifecycle()
 def owners():return {x:life.inspect(x) for x in entries}
 def expect(fn):
  try:fn()
  except (ValueError,RuntimeError):return
  raise AssertionError('Expected failure')
 try:
  for n in entries:life.resume(n,None)
  candidate={k:('new-'+k).encode() for k in t.SCOPE};plan=root/'plan';t.prepare(stage,plan,candidate,owners())
  (state/'busy').touch();expect(lambda:t.execute(stage,plan,life));(state/'busy').unlink();assert all(life.inspect(n)['version'].startswith('old-') for n in entries)
  t.execute(stage,plan,life);assert all(life.inspect(n)['version'].startswith('new-') for n in entries)
  assert all(t.file_hash(t.target(stage,k))==t.digest(v) for k,v in candidate.items())
  with sqlite3.connect(db) as c:count=c.execute('SELECT count(*) FROM events').fetchone()[0]
  c.close()
  t.execute(stage,plan,life,rollback=True);assert all(life.inspect(n)['version'].startswith('old-') for n in entries)
  assert all(t.file_hash(t.target(stage,k))==(t.digest(prior[k]) if k in prior else None) for k in t.SCOPE)
  with sqlite3.connect(db) as c:assert c.execute('SELECT count(*) FROM events').fetchone()[0]>count
  c.close()
  failure={**candidate,entries['publisher']:b'fail-ready'};p2=root/'failure';t.prepare(stage,p2,failure,owners());expect(lambda:t.execute(stage,p2,life));assert all(life.inspect(n)['version'].startswith('old-') for n in entries)
  assert all(t.file_hash(t.target(stage,k))==(t.digest(prior[k]) if k in prior else None) for k in t.SCOPE)
  assert (p2/'apply-transaction'/'recovered.json').is_file()
  print('PASS actual two disposable child processes + ephemeral loopback sockets, exact 22-file CAS, busy rejection, activation, rollback, startup failure recovery, preserved generated SQLite rows. No home listener or real service.')
 finally:
  for n in list(processes):life.drain(n,life.inspect(n))
