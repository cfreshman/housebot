"""Narrow current Kiosk Unified owner release adapter (review before apply).

Uses documented Windows console Ctrl+C against the exact isolated owner pair,
never TerminateProcess/Stop-Process. Does not touch TV owner, browser, capture,
credentials, queue data, or other processes. Current legacy root is explicit;
portable/migrated mapping is separate. No live signal occurs in plan mode.
"""
from pathlib import Path
import argparse,ctypes,hashlib,json,os,subprocess,sys,time,urllib.request
import kiosk_unified_transaction as tx
PORT=18776;STATION='http://127.0.0.1:18773';TOOLS=Path(__file__).resolve().parent;REPO=TOOLS.parent
SCOPE=('server.py','web/index.html','web/controller.js')
sha=lambda b:hashlib.sha256(b).hexdigest()
ROOT=VENV=SCRIPT=QUEUE=HERE=BASEPY=PLATFORM=None

def configure(args):
 global ROOT,VENV,SCRIPT,QUEUE,HERE,BASEPY,PLATFORM
 if os.name!='nt':raise SystemExit('This existing owner lifecycle is Windows-only.')
 PLATFORM=args.platform.resolve(strict=True);home=args.home.resolve(strict=True)
 if (PLATFORM.parent/'assembly.json').is_file():raise ValueError('Use the assembled component authority for a staged installation, not the legacy owner route.')
 ROOT=PLATFORM/'work'/'dot-box-kiosk-unified-stage';VENV=home/'.venv'/'Scripts'/'python.exe';SCRIPT=ROOT/'server.py';QUEUE=ROOT/'queue.json';HERE=args.review.resolve()
 if HERE.is_relative_to(REPO) or HERE.is_relative_to(ROOT):raise ValueError('Use a private review directory outside source and runtime roots.')
 BASEPY=Path(subprocess.check_output([str(VENV),'-B','-c','import sys;print(sys._base_executable)'],text=True,creationflags=subprocess.CREATE_NO_WINDOW).strip()).resolve(strict=True)
 if not QUEUE.is_file():raise ValueError('Existing Kiosk queue binding required.')
def ps(text):
 return subprocess.check_output(['pwsh.exe','-NoProfile','-NonInteractive','-Command',text],text=True,creationflags=subprocess.CREATE_NO_WINDOW)
def winargs(s):
 count=ctypes.c_int();shell=ctypes.windll.shell32;shell.CommandLineToArgvW.restype=ctypes.POINTER(ctypes.c_wchar_p);ptr=shell.CommandLineToArgvW(s,ctypes.byref(count));
 if not ptr:raise ValueError('Cannot parse exact incumbent argv')
 try:return [ptr[i] for i in range(count.value)]
 finally:ctypes.windll.kernel32.LocalFree(ptr)
def path_eq(a,b):return os.path.normcase(str(Path(a).resolve()))==os.path.normcase(str(Path(b).resolve()))
def listener():
 raw=subprocess.check_output(['netstat.exe','-ano','-p','tcp'],text=True,creationflags=subprocess.CREATE_NO_WINDOW);rows=[]
 for line in raw.splitlines():
  words=line.split()
  if len(words)>=5 and words[0]=='TCP' and words[1]==f'127.0.0.1:{PORT}' and words[3]=='LISTENING':rows.append(int(words[4]))
 if len(rows)>1:raise ValueError('Ambiguous Kiosk listener')
 return rows[0] if rows else None
def processes(pid):
 if type(pid) is not int or pid<=0:raise ValueError('Exact process PID required')
 query=f"$ErrorActionPreference='Stop';$p=Get-CimInstance Win32_Process -Filter 'ProcessId={pid}';if(!$p){{'null';exit}};$q=Get-CimInstance Win32_Process -Filter ('ProcessId='+$p.ParentProcessId);$v=@(Get-CimInstance Win32_Process -Filter \"Name='node.exe'\"|Where-Object {{$_.CommandLine -match 'dot-box-tv-window[\\\\/]tv-controller\\.mjs'}});[pscustomobject]@{{child=[pscustomobject]@{{pid=$p.ProcessId;parent=$p.ParentProcessId;exe=$p.ExecutablePath;argv=$p.CommandLine;started=$p.CreationDate.ToUniversalTime().ToString('o')}};launcher=if($q){{[pscustomobject]@{{pid=$q.ProcessId;exe=$q.ExecutablePath;argv=$q.CommandLine;started=$q.CreationDate.ToUniversalTime().ToString('o')}}}};tv=@($v|ForEach-Object{{[pscustomobject]@{{pid=$_.ProcessId;started=$_.CreationDate.ToUniversalTime().ToString('o');argv=$_.CommandLine}}}})}}|ConvertTo-Json -Compress -Depth 5"
 return json.loads(ps(query))
def same_command(record):
 args=winargs(record['argv']); tail=args[1:];return len(tail)==6 and tail[0]=='-B' and path_eq(tail[1],SCRIPT) and tail[2:4]==['--port',str(PORT)] and tail[4]=='--state' and path_eq(tail[5],QUEUE)
def status():
 with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/status',timeout=3) as r:
  v=json.load(r);return r.status==200 and isinstance(v,dict) and v.get('mode') in ('music','2d','3d','sim','slide','foreground')
def call_idle():
 req=urllib.request.Request(STATION+'/api/housebot/intercom',data=b'{"action":"list"}',headers={'Origin':STATION,'Content-Type':'application/json'},method='POST')
 with urllib.request.urlopen(req,timeout=4) as r:
  v=json.load(r);return r.status==200 and v.get('ready') is True and isinstance(v.get('pending'),list) and isinstance(v.get('active'),list) and not v['pending'] and not v['active']
def console(pid,members=None):
 command=[str(BASEPY),'-B',str(TOOLS/'kiosk_console_control.py'),'interrupt' if members else 'inspect',str(pid)]
 if members:command.extend(map(str,members))
 return json.loads(subprocess.check_output(command,text=True,creationflags=subprocess.CREATE_NO_WINDOW))['members']
def inspect_identity():
 pid=listener()
 if pid is None:raise ValueError('No incumbent Kiosk listener')
 info=processes(pid)
 if not info or not info.get('launcher') or len(info['tv'])!=1:raise ValueError('Cannot establish exact current Kiosk/TV ownership')
 child=info['child'];parent=info['launcher']
 if child['parent']!=parent['pid'] or not path_eq(child['exe'],BASEPY) or not path_eq(parent['exe'],VENV) or not same_command(child) or not same_command(parent):raise ValueError('Incumbent is not exact Kiosk launcher/server pair')
 members=console(pid)
 if set(members)!={child['pid'],parent['pid']}:raise ValueError('Kiosk console contains unrelated process')
 tv=info['tv'][0];tv_args=winargs(tv.pop('argv'));expected_tv=PLATFORM/'work'/'dot-box-tv-window'/'tv-controller.mjs'
 if not any(path_eq(x,expected_tv) for x in tv_args[1:] if x.lower().endswith('.mjs')):raise ValueError('Exact paired TV owner path not established')
 binding=sha(json.dumps({'script':str(SCRIPT),'queue':str(QUEUE),'port':PORT,'python':str(VENV),'tv':[tv]},sort_keys=True).encode())
 return {'pid':child['pid'],'launcher':parent['pid'],'started':child['started'],'launcherStarted':parent['started'],'members':members,'binding':binding,'tv':info['tv'][0]}
def read_ui_hashes():
 result={}
 for url,n in (('/','web/index.html'),('/controller.js','web/controller.js')):
  with urllib.request.urlopen(f'http://127.0.0.1:{PORT}'+url,timeout=3) as r:result[n]=sha(r.read())
 return result
def background():
 s=json.loads((ROOT.parent/'dot-box-tv-window'/'window-status.json').read_bytes());return s.get('state')=='running' and s.get('mode')=='background' and s.get('url')==f'http://127.0.0.1:{PORT}/'
def static_index(review):return [n for n in SCOPE if review['before'][n]!=review['after'][n]]==['web/index.html']
class Owner:
 def __init__(self):self.stopped_queue=None
 def inspect(self):
  r=inspect_identity();r['ready']=status();r['idle']=call_idle();return r
 def assert_stopped(self):
  if listener() is not None:raise ValueError('Kiosk owner still listening; no source mutation')
 def drain(self,expected):
  current=self.inspect()
  if current!=expected or not current['idle'] or not current['ready']:raise ValueError('Kiosk owner changed or busy')
  console(current['pid'],current['members'])
  deadline=time.monotonic()+20
  while time.monotonic()<deadline:
   if listener() is None:
    alive=json.loads(ps(f"@({current['pid']},{current['launcher']})|ForEach-Object{{Get-CimInstance Win32_Process -Filter ('ProcessId='+$_)}}|Measure-Object|Select-Object -ExpandProperty Count|ConvertTo-Json"))
    if alive==0:self.stopped_queue=sha(QUEUE.read_bytes());return
   time.sleep(.25)
  raise RuntimeError('Normal Kiosk console did not close; no forced stop or source mutation')
 def resume(self,prior):
  self.assert_stopped()
  if self.stopped_queue is not None and sha(QUEUE.read_bytes())!=self.stopped_queue:raise ValueError('Queue changed while owner drained')
  logs=HERE/'runtime-logs';logs.mkdir(exist_ok=True);stamp=str(time.time_ns());si=subprocess.STARTUPINFO();si.dwFlags|=subprocess.STARTF_USESHOWWINDOW;si.wShowWindow=0
  with (logs/(stamp+'.out')).open('wb') as out,(logs/(stamp+'.err')).open('wb') as err:
   launched=subprocess.Popen([str(VENV),'-B',str(SCRIPT),'--port',str(PORT),'--state',str(QUEUE)],cwd=ROOT,creationflags=subprocess.CREATE_NEW_CONSOLE,startupinfo=si,stdout=out,stderr=err)
  deadline=time.monotonic()+25
  last=None
  while time.monotonic()<deadline:
   if launched.poll() is not None:raise RuntimeError('Normal Kiosk owner startup exited')
   try:
    r=self.inspect()
    if r['launcher']==launched.pid and r['binding']==prior['binding'] and r['ready'] and r['idle'] and read_ui_hashes()=={n:sha((ROOT/n).read_bytes()) for n in SCOPE if n.endswith(('.html','.js'))}:return r
    last=r
   except (OSError,ValueError,subprocess.SubprocessError):pass
   time.sleep(.3)
  # Only a genuinely identified launched pair may be stopped for recovery.
  if last and last['launcher']==launched.pid and last['binding']==prior['binding'] and last['idle'] and last['ready']:self.drain(last)
  elif launched.poll() is None:raise RuntimeError('Replacement owner not safely identified; stop recovery, no forced termination')
  raise RuntimeError('Normal Kiosk owner readiness not confirmed')
def source_review(lock):
 return tx.plan(ROOT,lock['assets'],{n:(HERE/n).read_bytes() for n in SCOPE})
def dump(p,value):p.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n',encoding='utf8')
def plan():
 if HERE.exists():raise ValueError('Use a fresh private review directory')
 canonical=REPO/'modules'/'native'/'dot-box-kiosk-unified-stage';o=Owner();a=o.inspect();time.sleep(3);b=o.inspect()
 if a!=b or not a['ready'] or not a['idle']:raise ValueError('Kiosk or call changed; no plan')
 # Resolve only the exact existing source mapping and freeze the candidate/current bytes.
 current={n:(ROOT/n).read_bytes() for n in SCOPE};candidate={n:(canonical/n).read_bytes() for n in SCOPE};lock={'assets':{n:{'before':sha(current[n]),'after':sha(candidate[n])} for n in SCOPE}}
 if current==candidate:print('Existing Kiosk owner already matches the three reviewed sources');return
 observed=read_ui_hashes();expected={n:lock['assets'][n]['before'] for n in SCOPE if n.endswith(('.html','.js'))}
 if observed!=expected:raise ValueError('Actual served static preimage differs')
 HERE.mkdir(parents=True,mode=0o700);(HERE/'web').mkdir()
 for n in SCOPE:
  (HERE/n).write_bytes(candidate[n]);(HERE/(n+'.before')).write_bytes(current[n])
 dump(HERE/'LOCK.json',lock);source_review(lock)
 plan={'owner':a,'lockSha':sha((HERE/'LOCK.json').read_bytes()),'scope':lock['assets'],'queueBinding':str(QUEUE),'args':['-B',str(SCRIPT),'--port',str(PORT),'--state',str(QUEUE)],'createdAt':time.time(),'normalSignal':'none (static index only)' if [n for n in SCOPE if current[n]!=candidate[n]]==['web/index.html'] else 'CTRL_C_EVENT exact isolated console pair','captureGate':'requires fresh explicit owner no scan confirmation; this operator does not assert unavailable device-local state'};dump(HERE/'PRODUCTION-PLAN.json',plan);print(json.dumps({'planSha':sha((HERE/'PRODUCTION-PLAN.json').read_bytes()),'owner':a,'scope':list(SCOPE),'queueBindingVerified':True,'actualServedPreimages':observed,'noLiveChange':True}))
def apply(plan_sha):
 p=HERE/'PRODUCTION-PLAN.json';raw=p.read_bytes()
 if sha(raw)!=plan_sha:raise ValueError('Use approved exact plan SHA')
 plan=json.loads(raw);lock_raw=(HERE/'LOCK.json').read_bytes();lock=json.loads(lock_raw)
 if sha(lock_raw)!=plan['lockSha']:raise ValueError('Lock changed')
 canonical=REPO/'modules'/'native'/'dot-box-kiosk-unified-stage'
 if any(sha((canonical/n).read_bytes())!=lock['assets'][n]['after'] for n in SCOPE):raise ValueError('Reviewed source changed; replan')
 owner=Owner();a=owner.inspect();time.sleep(3);b=owner.inspect()
 if a!=b or a!=plan['owner'] or not a['idle']:raise ValueError('Owner/call changed; replan')
 review=source_review(lock);r=tx.execute_static_index(ROOT,review,owner,read_ui_hashes,background) if static_index(review) else tx.execute(ROOT,review,owner);dump(HERE/'ACTIVE.json',r);print(json.dumps(r))
def restore(plan_sha):
 raw=(HERE/'PRODUCTION-PLAN.json').read_bytes()
 if sha(raw)!=plan_sha:raise ValueError('Use approved exact plan SHA')
 plan=json.loads(raw);lock_raw=(HERE/'LOCK.json').read_bytes()
 if sha(lock_raw)!=plan['lockSha']:raise ValueError('Lock changed')
 lock=json.loads(lock_raw);review={'before':{n:(HERE/(n+'.before')).read_bytes() for n in SCOPE},'after':{n:(HERE/n).read_bytes() for n in SCOPE},'hashes':lock['assets']}
 for n in SCOPE:
  if sha(review['before'][n])!=lock['assets'][n]['before'] or sha(review['after'][n])!=lock['assets'][n]['after']:raise ValueError('Exact rollback bytes changed')
 owner=Owner();a=owner.inspect();time.sleep(3);b=owner.inspect()
 if a!=b or not a['idle']:raise ValueError('Owner/call changed')
 active=json.loads((HERE/'ACTIVE.json').read_bytes());r=tx.execute_static_index(ROOT,review,owner,read_ui_hashes,background,rollback=True,active=active) if static_index(review) else tx.execute(ROOT,review,owner,rollback=True,active=active);dump(HERE/'RESTORED.json',r);print(json.dumps(r))
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=('plan','apply','restore'));parser.add_argument('--platform',required=True,type=Path,help='Existing legacy platform root with the exact current Kiosk owner');parser.add_argument('--home',required=True,type=Path,help='Existing home root with its Python venv');parser.add_argument('--review',required=True,type=Path,help='Private external review directory');parser.add_argument('--plan-sha');args=parser.parse_args();configure(args)
 if args.action=='plan':plan()
 elif args.action=='apply' and args.plan_sha:apply(args.plan_sha)
 elif args.action=='restore' and args.plan_sha:restore(args.plan_sha)
 else:raise SystemExit('Apply/restore requires approved exact --plan-sha')
