"""Private disposable test of exact worker-route launcher; no live process start."""
import hashlib,json,os,pathlib,runpy,subprocess,sys,tempfile,time,types,msvcrt
from unittest.mock import patch
SOURCE=pathlib.Path(__file__).with_name('worker-route.py')
class Missing(Exception):pass
class Denied(Exception):pass
class FakeProcess:
 def __init__(self,pid,created,argv,exe,cwd):self.pid=pid;self.created=created;self.argv=argv;self.executable=exe;self.directory=cwd;self.info={'name':'python.exe'}
 def create_time(self):return self.created
 def exe(self):return self.executable
 def cwd(self):return self.directory
 def cmdline(self):return self.argv
 def name(self):return 'python.exe'
class FakeWorker:
 def __init__(self,pid,exit_code=None):self.pid=pid;self.exit_code=exit_code
 def poll(self):return self.exit_code

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def run_case(name,scenario):
 with tempfile.TemporaryDirectory(prefix='housebot-route-recovery-') as td:
  t=pathlib.Path(td);repo=t/'repo';tools=repo/'tools';tools.mkdir(parents=True);(repo/'modules').mkdir();script=tools/'worker-route.py';script.write_bytes(SOURCE.read_bytes());home=t/'home';home.mkdir();stage=t/'stage';stage.mkdir();routes=t/'routes';routes.mkdir();relative='src/housebot/perception/live_pose_snapshot_broker.py';key='H/'+relative;original=home/relative;original.parent.mkdir(parents=True);original.write_text('original observed source');target=stage/'housebot'/relative;target.parent.mkdir(parents=True);target.write_text('installed source');exe=str(home/'venv'/'python.exe');cwd=str(home);argv=[exe,'-B','-u',str(original),'--broker-input','--fps','1'];row=dict(old=77,active=111,created=123.0,slot=3,exe=exe,cwd=cwd,args=argv,priority=32,key=key,mode='assembled',original=str(original),source=sha(original),target=str(target));record=routes/'77.json';record.write_text(json.dumps(row));(repo/'modules/layout.json').write_text(json.dumps({key:{'sha':sha(original),'observed':True}}));(stage/'assembly.json').write_text(json.dumps({'existingPaths':True,'unbound':[],'files':{key:sha(target)}}));registry={};launches=[];failed=False;lock=None
  if scenario=='live':registry[111]=FakeProcess(111,123.0,argv,exe,cwd)
  if scenario=='reused':registry[111]=FakeProcess(111,999.0,['unrelated'],exe,cwd)
  if scenario=='duplicate':registry[222]=FakeProcess(222,555.0,argv[:3]+[str(target)]+argv[4:],exe,cwd)
  if scenario=='sourceCas':original.write_text('changed original')
  if scenario=='targetCas':target.write_text('changed target')
  if scenario=='drained':row['mode']='drained';record.write_text(json.dumps(row))
  if scenario=='lock':
   lock=record.with_suffix('.recover.lock').open('w+b');lock.write(b'0');lock.flush();lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
  old_record=record.read_bytes()
  def process(pid):
   if pid not in registry:raise Missing(pid)
   return registry[pid]
  def popen(actual,**kwargs):
   launches.append((actual,kwargs));pid=333;registry[pid]=FakeProcess(pid,777.0,actual,kwargs['executable'],kwargs['cwd']);return FakeWorker(pid,1 if scenario=='startupFail' else None)
  fake=types.SimpleNamespace(Process=process,process_iter=lambda fields:list(registry.values()),NoSuchProcess=Missing,AccessDenied=Denied,pid_exists=lambda pid:pid in registry)
  try:
   with patch.dict(sys.modules,{'psutil':fake}),patch.object(sys,'argv',[str(script),'recover','--stage',str(stage),'--home',str(home),'--pid','77','--wait','0']),patch.object(subprocess,'Popen',popen),patch.object(time,'sleep',lambda _:None):
    try:runpy.run_path(str(script),run_name='__main__')
    except SystemExit as e:failed=e.code!=0
    except RuntimeError:failed=True
  finally:
   if lock:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1);lock.close()
  success=scenario in ('dead','reused');assert failed!=success,(name,failed,success)
  if success:
   assert len(launches)==1;actual,kwargs=launches[0];assert actual==argv[:3]+[str(target)]+argv[4:];assert kwargs['exe' if 'exe' in kwargs else 'executable']==exe and kwargs['cwd']==cwd;assert kwargs['env']['TH_HOUSEBOT_STATE']==str(home/'state');assert kwargs['env']['PYTHONPATH'].split(os.pathsep)[0]==str(stage/'housebot/src');assert kwargs['creationflags']&subprocess.CREATE_NO_WINDOW;result=json.loads(record.read_bytes());assert result['active']==333 and result['mode']=='assembled' and result['created']==777.0;assert result['args']==argv
  else:
   assert record.read_bytes()==old_record;assert len(launches)==(1 if scenario=='startupFail' else 0)
  print(name,'PASS')
for label,scenario in [('confirmed dead exact route','dead'),('PID reused unrelated identity','reused'),('same recorded live owner refused','live'),('matching existing launcher/child refused','duplicate'),('original preimage mismatch refused','sourceCas'),('installed assembly mismatch refused','targetCas'),('wrong lifecycle refused','drained'),('another recovery lock refused','lock'),('startup failure retains old receipt','startupFail')]:run_case(label,scenario)
