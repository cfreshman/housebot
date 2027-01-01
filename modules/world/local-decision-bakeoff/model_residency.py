"""Shared native-service residency for ordinary authorized decision and vision calls.
Callers hold resident() for the full request. No background model changes.
The existing GPU lease still excludes all other heavy services.
"""
from contextlib import contextmanager
from pathlib import Path
import datetime as dt,json,os,subprocess,sys,time,urllib.request
import psutil
HERE=Path(__file__).resolve().parent
STATE=HERE.parents[1]/'state'
sys.path.insert(0,str(HERE.parents[1]/'src/housebot/runtime'))
from perception_scheduler import exclusive_resource
REQUEST_LOCK=STATE/'runtime-leases/box-model-request.lock'
OWNER='housebot-residency-v1'
MODELS={
 'decision':('serve_sensenova_q4.py','sensenova-service-status.json','sensenova-service.stop',18777),
 'vision':('serve_lfm3_vl.py','lfm3-service-status.json','lfm3-service.stop',18781),
}
GROUP_STATUS=HERE/'group-model-service-status.json'
GROUP_STOP=HERE/'group-model-service.stop'
def group_status():
 try:return json.loads(GROUP_STATUS.read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return {}
def group_active():
 p=group_status().get('supervisorPid')
 if type(p) is not int:return False
 try:return any(Path(a).name.lower()=='group_model_service.py' for a in psutil.Process(p).cmdline())
 except (psutil.NoSuchProcess,psutil.AccessDenied):return False
def group_ready():
 d=group_status()
 if d.get('state')!='ready' or not group_active():return False
 for kind in MODELS:
  a=status(kind)
  if a.get('state')!='ready' or a.get('supervisorPid')!=d.get('supervisorPid') or not psutil.pid_exists(a.get('serverPid',-1)):return False
 return True
def fresh_capacity_after(ts,ram=4500,gpu=4000,seconds=15):
 from perception_health import TransitionCapacity
 end=time.monotonic()+seconds
 gate=TransitionCapacity(ts)
 while time.monotonic()<end:
  try:
   h=json.loads((STATE/'perception-health.json').read_text(encoding='utf-8-sig'))
   if gate.enough(h,ram,gpu) and time.monotonic()<end:return True
  except (OSError,ValueError,KeyError):pass
  time.sleep(.5)
 return False
def status(kind):
 try:return json.loads((HERE/MODELS[kind][1]).read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return {}
def supervisor_active(kind,doc=None):
 doc=doc or status(kind);pid=doc.get('supervisorPid')
 if type(pid) is not int:return False
 try:
  proc=psutil.Process(pid);args=proc.cmdline()
  return proc.is_running() and any(Path(arg).name.lower()==MODELS[kind][0].lower() for arg in args)
 except (psutil.NoSuchProcess,psutil.AccessDenied):return False
def ready(kind):
 d=status(kind)
 if d.get('state')!='ready' or not supervisor_active(kind,d):return False
 try:
  pid=d.get('serverPid');return type(pid) is int and psutil.pid_exists(pid)
 except (ValueError,TypeError):return False
def wait_until(fn,seconds):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  if fn():return True
  time.sleep(.25)
 return bool(fn())
def stop(kind):
 doc=status(kind)
 if not supervisor_active(kind,doc):return
 pids=[doc.get('supervisorPid'),doc.get('serverPid')]
 marker=HERE/MODELS[kind][2]
 if not marker.exists():
  try:
   with marker.open('x',encoding='utf-8') as f:json.dump({'owner':OWNER,'requestedAt':time.time()},f)
  except FileExistsError:pass
 if not wait_until(lambda:all(type(pid) is not int or not psutil.pid_exists(pid) for pid in pids),24):raise RuntimeError('native model did not shut down; no forced stop')
 # Require actual lease release, not merely a status-file transition.
 def released():
  with exclusive_resource(STATE/'runtime-leases/box-gpu-heavy.lock') as got:return got
 if not wait_until(released,5):raise RuntimeError('GPU lease remains busy')
def start(kind):
 if not fresh_capacity_after(time.time()):raise RuntimeError('fresh host memory unavailable')
 script,_,stopname,_=MODELS[kind];marker=HERE/stopname
 if marker.exists():
  try:owned=json.loads(marker.read_text(encoding='utf-8-sig')).get('owner')==OWNER
  except (OSError,ValueError,AttributeError):owned=False
  if not owned:raise RuntimeError('model explicitly paused')
  marker.unlink()
 with (HERE/f'{kind}-residency-supervisor.out').open('a',encoding='utf-8') as log:
  subprocess.Popen([sys.executable,'-B',str(HERE/script)],cwd=str(HERE),stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
 if not wait_until(lambda:ready(kind),40):raise RuntimeError('native model startup unavailable')
SWITCH=HERE/'vision-switch-request.json'
SWITCH_STATUS=HERE/'vision-switch-status.json'
def group_kind_ready(kind,variant=None):
 d=group_status();a=status(kind)
 if not group_active() or a.get('state')!='ready' or a.get('supervisorPid')!=d.get('supervisorPid'):return False
 pid=a.get('serverPid')
 if type(pid) is not int or not psutil.pid_exists(pid):return False
 if kind=='vision' and variant is not None:return a.get('visionMode','vl')==variant
 return True
def switch_receipt():
 try:return json.loads(SWITCH_STATUS.read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return {}
def reconcile_ready_vision_request():
 # Called only while REQUEST_LOCK is held. A request for the already-ready
 # variant is a completed no-op, not an in-flight switch. The running group
 # ignores this same-mode marker, so acknowledge exactly that request here.
 try:
  q=json.loads(SWITCH.read_text(encoding='utf-8-sig'));group=group_status();mode=q.get('variant');ident=q.get('id')
  if q.get('owner')!=OWNER or q.get('supervisorPid')!=group.get('supervisorPid') or mode not in ('vl','omni') or not isinstance(ident,str) or not group_kind_ready('vision',mode):return
  if json.loads(SWITCH.read_text(encoding='utf-8-sig'))!=q:return
  receipt={'id':ident,'state':'ready','requested':mode,'current':mode,'supervisorPid':q['supervisorPid'],'atUnix':time.time(),'reason':'already-ready; no swap required'}
  import uuid
  tmp=SWITCH_STATUS.with_name(SWITCH_STATUS.name+'.'+uuid.uuid4().hex+'.tmp')
  tmp.write_text(json.dumps(receipt),encoding='utf8');os.replace(tmp,SWITCH_STATUS)
  if json.loads(SWITCH.read_text(encoding='utf-8-sig'))==q:SWITCH.unlink()
 except (FileNotFoundError,ValueError,TypeError,AttributeError,OSError):return

def ensure(kind,variant='vl',*,_timing=None):
 if kind=='decision':
  if group_active() and (group_kind_ready('decision') or wait_until(lambda:group_kind_ready('decision'),40)):return
  raise RuntimeError('shared decision service unavailable; no automatic model replacement')
 if variant not in ('vl','omni'):raise ValueError('unknown vision variant')
 if not group_active():raise RuntimeError('shared native group unavailable')
 if not group_status().get('dynamicVision'):
  if variant=='vl' and group_ready():return
  raise RuntimeError('independent vision switching unavailable')
 reconcile_ready_vision_request()
 if group_kind_ready('vision',variant):return
 # Previous caller might have timed out while its trusted transition drained. Allow it to settle before emitting a new request.
 if SWITCH.exists():
  if _timing is not None:_timing['priorSwitchPending']=True
  if not wait_until(lambda:not SWITCH.exists() or not group_active(),65):raise RuntimeError('vision transition still in progress')
  if group_kind_ready('vision',variant):return
 if not group_kind_ready('vision') and status('vision').get('state') not in ('unavailable',):
  if not wait_until(lambda:group_kind_ready('vision') or status('vision').get('state')=='unavailable' or not group_active(),35):raise RuntimeError('vision recovery still in progress')
 if not group_active() or not group_kind_ready('decision'):raise RuntimeError('shared decision group unavailable; do not switch')
 if group_kind_ready('vision',variant):return
 import uuid
 ident=uuid.uuid4().hex
 doc={'owner':OWNER,'id':ident,'supervisorPid':group_status()['supervisorPid'],'variant':variant,'requestedAt':time.time()}
 # Trusted dispatcher only. Existing request lock is held across switch and inference.
 with SWITCH.open('x',encoding='utf8') as f:json.dump(doc,f)
 if _timing is not None:_timing['switchPostedNs']=time.monotonic_ns()
 end=time.monotonic()+95
 # A temporarily unreadable status file is not evidence that the owner
 # exited. Wait for this transition only. Never accept a replacement
 # supervisor or infer readiness from the process being present.
 owner=doc['supervisorPid']
 def outcome(code):
  if _timing is not None:_timing['switchOutcome']=code
 while time.monotonic()<end:
  q=switch_receipt()
  group=group_status()
  active_pid=group.get('supervisorPid')
  if type(active_pid) is int and active_pid!=owner:
   outcome('different-supervisor')
   raise RuntimeError('vision supervisor changed during transition')
  if not psutil.pid_exists(owner):
   outcome('supervisor-exited')
   raise RuntimeError('vision supervisor exited during transition')
  if active_pid is None and _timing is not None:
   _timing['missingSupervisorReads']=_timing.get('missingSupervisorReads',0)+1
  if q.get('id')==ident and q.get('supervisorPid')==owner and q.get('requested')==variant:
   if q.get('state')=='unavailable':
    outcome('provider-unavailable')
    raise RuntimeError('requested vision variant unavailable; retained decision service')
   if (q.get('state')=='ready' and q.get('current')==variant and active_pid==owner
       and group_kind_ready('vision',variant) and group_status().get('supervisorPid')==owner):
    outcome('ready')
    return
  time.sleep(.25)
 outcome('deadline')
 raise RuntimeError('vision switch not ready; no silent fallback')

def _elapsed_ms(start,stop):
 return None if start is None or stop is None else round((stop-start)/1e6,3)

def _phase_summary(t):
 # Durations use one monotonic clock. Switch time is part of readiness.
 ms=_elapsed_ms
 acquired=t.get('acquiredNs')
 entered=t.get('callerEnteredNs')
 return dict(t,waitMs=ms(t['queuedNs'],acquired if acquired is not None else t['endedNs']),
             ensureMs=ms(acquired,entered if entered is not None else t['endedNs']),
             switchToReadyMs=ms(t.get('switchPostedNs'),entered),
             callerMs=ms(entered,t.get('callerExitedNs')),
             heldMs=ms(acquired,t['endedNs']))

def _emit_timing(t):
 # Called outside the lease. One best-effort append, no other lock, retries,
 # arguments, marker contents, model output, exception text or household data.
 try:
  t['endedNs']=time.monotonic_ns()
  row=json.dumps(_phase_summary(t),separators=(',',':'),allow_nan=False)
  with (HERE/'model-residency-timing.jsonl').open('ab',buffering=0) as log:
   log.write((row+'\n').encode('ascii'))
 except Exception:
  pass

@contextmanager
def resident(kind,variant='vl',*,clip_timing=None):
 if kind not in MODELS:raise ValueError('unknown native model kind')
 end=time.monotonic()+95
 t={'schema':1,'workerPid':os.getpid(),'queuedUtcNs':time.time_ns(),
    'queuedNs':time.monotonic_ns(),'missedPolls':0,'outcome':'queue-exit',
    'model':'decision' if kind=='decision' else variant if variant in ('vl','omni') else 'unknown'}
 # Optional internal correlation only. Never a prompt, file path, frame hash or actor.
 if clip_timing is not None:
  ident,ordinal=clip_timing
  if isinstance(ident,str) and len(ident)==32 and all(c in '0123456789abcdef' for c in ident) and type(ordinal) is int and ordinal>0:
   t.update(clipRequestId=ident,packetOrdinal=ordinal)
 from request_order import pending_request,in_order
 ticket=pending_request(REQUEST_LOCK,end,t)
 t['queuePolls']=0
 try:
  while time.monotonic()<end:
   if not in_order(ticket,t):
    t['queuePolls']+=1
    time.sleep(.15)
    continue
   with exclusive_resource(REQUEST_LOCK) as held:
    lock_ns=time.monotonic_ns()
    if held and in_order(ticket,t,locked=True):
     t['acquiredNs']=lock_ns
     t['orderCheckMs']=_elapsed_ms(t['acquiredNs'],time.monotonic_ns())
     t['outcome']='readiness-exit'
     from contextlib import ExitStack
     from vision_constrained import admitted,eligible
     with ExitStack() as providers:
      group=group_status();owner=group.get('supervisorPid')
      if group_active() and eligible(kind,variant,group,status('vision'),group_kind_ready('decision'),SWITCH.exists()):
       def valid():
        current=group_status();vision=status('vision')
        return group_active() and current.get('supervisorPid')==owner and current.get('state')=='vision-unavailable' and vision.get('supervisorPid')==owner and vision.get('state')=='unavailable' and group_kind_ready('decision') and not SWITCH.exists()
       providers.enter_context(admitted(valid))
       t['visionProvider']='constrained-vl-request-scoped'
      else:ensure(kind,variant,_timing=t)
      t['callerEnteredNs']=time.monotonic_ns()
      t['outcome']='caller-raised'
      try:
       yield
       t['outcome']='caller-returned'
      finally:
       t['callerExitedNs']=time.monotonic_ns()
     return
   t['missedPolls']+=1
   time.sleep(.15)
  raise RuntimeError('native model request queue busy')
 finally:
  try:
   if ticket is not None:ticket.close()
  finally:_emit_timing(t)

