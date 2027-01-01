#!/usr/bin/env python3
"""Owner-operated Kiosk Sim worker. Idle unless explicitly enabled.
No model call. No service or schedule installation. One distinct 15-minute
completed submission at most per 15 minutes. Busy scheduled ticks skip.
"""
import argparse,contextlib,datetime,hashlib,json,os,secrets,shutil,sys,time,uuid
from pathlib import Path
for key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ.setdefault(key,'1')
INTERVAL=900
HERE=Path(__file__).resolve().parent
def roots():
 if os.name=='nt':
  return Path(os.environ.get('KIOSKSIM_RUNS',r'D:\turtle-hares\kiosk-sim-runs')),Path(os.environ.get('KIOSKSIM_ARCHIVE',r'E:\turtle-hares\kiosk-sim-archive'))
 return Path(os.environ.get('KIOSKSIM_RUNS',HERE/'../work/kiosk-sim-runs')).resolve(),Path(os.environ.get('KIOSKSIM_ARCHIVE',HERE/'../work/kiosk-sim-archive')).resolve()
def iso(t=None):return datetime.datetime.fromtimestamp(t if t is not None else time.time(),datetime.timezone.utc).isoformat().replace('+00:00','Z')
def epoch(s):
 try:return datetime.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
 except (ValueError,AttributeError,TypeError,OverflowError):return 0
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def atomic_json(path,x):
 path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_name('.'+path.name+'-'+uuid.uuid4().hex+'.tmp')
 with temp.open('w') as f:json.dump(x,f,indent=2);f.flush();os.fsync(f.fileno())
 os.replace(temp,path)
def get_state(runs):
 try:return json.loads((runs/'state.json').read_text())
 except FileNotFoundError:return {'version':1,'enabled':False,'lastPublished':None}
@contextlib.contextmanager
def lock(runs):
 runs.mkdir(parents=True,exist_ok=True)
 f=(runs/'generator.lock').open('a+b');f.seek(0,2)
 if f.tell()==0:f.write(b'\0');f.flush()
 f.seek(0);owned=False
 try:
  try:
   if os.name=='nt':
    import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
   else:
    import fcntl;fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
   owned=True
  except OSError:pass
  yield owned
 finally:
  if owned:
   if os.name=='nt':
    f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
   else:fcntl.flock(f.fileno(),fcntl.LOCK_UN)
  f.close()
def newest(archive):
 t=0.
 if archive.is_dir():
  for d in archive.iterdir():
   if not d.is_dir() or d.name.startswith('.'):continue
   try:
    m=json.loads((d/'manifest.json').read_text())
    if m.get('kind')=='sim' and m.get('id')==d.name:t=max(t,epoch(m.get('completedAt')))
   except (OSError,ValueError):pass
 return t
def admissible(runs,archive,now=None):
 now=time.time() if now is None else now
 prior=max(epoch(get_state(runs).get('lastPublished')),newest(archive))
 return now>=prior+INTERVAL
def generate(path,seed,duration=900,threads=2):
 from sim_core import simulate
 from replay import render
 from validate import validate
 path=Path(path);path.mkdir(parents=True,exist_ok=True);source=path/'source';source.mkdir(exist_ok=True)
 names=('sim_core.py','replay.py','validate.py','producer.py')
 for name in names:
  dest=source/name;src=HERE/name
  if dest.exists() and sha(dest)!=sha(src):raise ValueError('Resume requires original source snapshot: '+name)
  if not dest.exists():shutil.copy2(src,dest)
 t=time.monotonic();started=iso()
 simulate(path,seed,duration=duration)
 checked=validate(path);video=render(path,threads=threads)
 spec=json.loads((path/'spec.json').read_text())
 result={'version':1,'kind':'sim','status':'ready','startedAt':started,'seed':seed,'durationSeconds':duration,'title':spec['title'],'family':spec['family'],'direction':spec['direction'],'palette':spec['palette']['name'],'videoSha256':sha(path/'art.mp4'),'videoBytes':(path/'art.mp4').stat().st_size,'generationSeconds':time.monotonic()-t,'validation':checked,'sourceHashes':{n:sha(source/n) for n in names}}
 atomic_json(path/'preview.json',result);return result
def publish(path,runs,archive,now=None):
 path=Path(path);now=time.time() if now is None else now
 if not admissible(runs,archive,now):return {'status':'cadence','nextAt':iso(max(newest(archive),epoch(get_state(runs).get('lastPublished')))+INTERVAL)}
 m=json.loads((path/'preview.json').read_text())
 if m.get('status')!='ready' or m.get('durationSeconds')!=900 or m.get('validation',{}).get('status')!='PASS' or m['videoSha256']!=sha(path/'art.mp4') or (path/'art.mp4').stat().st_size!=m['videoBytes']:raise ValueError('Only a validated 900-second immutable capture can be published')
 id=m['videoSha256'];archive.mkdir(parents=True,exist_ok=True);target=archive/id
 if target.exists():return {'status':'duplicate','id':id}
 renderinfo=json.loads((path/'render.json').read_text())['video'];streams=renderinfo['streams']
 if len(streams)!=1 or streams[0].get('codec_type')!='video' or abs(float(renderinfo['format']['duration'])-900)>.06:raise ValueError('Invalid exported media metadata')
 pending=archive/('.pending-'+uuid.uuid4().hex);pending.mkdir()
 # No arbitrary generated code or external assets; archive exact config, solver,
 # replay, field chunks, video/poster and evidence. The scratch checkpoint stays scratch.
 files=[path/x for x in ('spec.json','simulation.json','validation.json','history.npz','render.json','art.mp4','poster.png','preview.json')]
 files+=sorted((path/'fields').glob('part-*.npz'))
 names=('sim_core.py','replay.py','validate.py','producer.py')
 for n in names:
  q=path/'source'/n
  if not q.is_file() or m.get('sourceHashes',{}).get(n)!=sha(q):raise ValueError('Missing or changed generation source '+n)
  files.append(q)
 entries=[]
 for src in files:
  rel=Path('fields')/src.name if src.parent.name=='fields' else Path('source')/src.name if src.parent.name=='source' else Path(src.name)
  dest=pending/rel;dest.parent.mkdir(parents=True,exist_ok=True);digest=sha(src);shutil.copy2(src,dest)
  if sha(dest)!=digest:raise IOError('Archive copy checksum mismatch')
  entries.append({'name':rel.as_posix(),'bytes':dest.stat().st_size,'sha256':digest})
 m={**m,'id':id,'completedAt':iso(now),'files':entries};atomic_json(pending/'manifest.json',m)
 os.replace(pending,target)
 state=get_state(runs);state['lastPublished']=m['completedAt'];atomic_json(runs/'state.json',state)
 return {'status':'published','id':id,'completedAt':m['completedAt'],'archive':str(target)}
def main():
 p=argparse.ArgumentParser();p.add_argument('action',choices=['status','enable','pause','preview','publish-preview','tick']);p.add_argument('--runs',type=Path);p.add_argument('--archive',type=Path);p.add_argument('--path',type=Path);p.add_argument('--seed',type=int);p.add_argument('--duration',type=int,default=900);p.add_argument('--threads',type=int,default=2)
 a=p.parse_args();r,b=roots();runs=a.runs or r;archive=a.archive or b
 if a.action=='status':
  print(json.dumps({**get_state(runs),'archive':str(archive),'newest':iso(newest(archive)) if newest(archive) else None,'eligible':admissible(runs,archive)},indent=2));return
 if a.action in ('enable','pause'):
  s=get_state(runs);s['enabled']=a.action=='enable';atomic_json(runs/'state.json',s);print(json.dumps(s));return
 with lock(runs) as owned:
  if not owned:print(json.dumps({'status':'busy'}));return
  if a.action=='publish-preview':
   if not a.path:raise ValueError('preview path required')
   print(json.dumps(publish(a.path,runs,archive)));return
  if a.action=='tick':
   state=get_state(runs)
   if not state['enabled']:print(json.dumps({'status':'disabled'}));return
   if a.duration!=900:raise ValueError('scheduled capture must be 900 seconds')
   pending=state.get('pendingRun')
   if pending:
    path=Path(pending['path']);seed=int(pending['seed'])
    if (path/'preview.json').is_file():receipt=json.loads((path/'preview.json').read_text())
    else:receipt=generate(path,seed,duration=900,threads=a.threads)
   else:
    now=time.time()
    if now<epoch(state.get('lastStarted'))+INTERVAL:print(json.dumps({'status':'start-cadence'}));return
    seed=a.seed if a.seed is not None else secrets.randbits(32)
    if not 0<=seed<=0xffffffff:raise ValueError('Invalid seed')
    path=a.path or runs/('run-'+str(uuid.uuid4()))
    state=get_state(runs);state['lastStarted']=iso(now);state['pendingRun']={'path':str(path.resolve()),'seed':seed};atomic_json(runs/'state.json',state)
    receipt=generate(path,seed,duration=900,threads=a.threads)
   # Start spacing is distinct from completion spacing: normal 14-minute jobs
   # can start on successive 15-minute lanes. A faster next run waits (idle)
   # only until the previous submission's actual +15-minute publication time.
   due=max(newest(archive),epoch(get_state(runs).get('lastPublished')))+INTERVAL
   delay=max(0.,due-time.time())
   if delay:
    print(json.dumps({'status':'waiting-for-submission-cadence','seconds':delay}),flush=True);time.sleep(delay)
   result=publish(path,runs,archive)
   if result['status'] in ('published','duplicate'):
    state=get_state(runs);state.pop('pendingRun',None);atomic_json(runs/'state.json',state)
   print(json.dumps(result));return
  seed=a.seed if a.seed is not None else secrets.randbits(32)
  if not 0<=seed<=0xffffffff:raise ValueError('Invalid seed')
  path=a.path or runs/('run-'+str(uuid.uuid4()))
  receipt=generate(path,seed,duration=a.duration,threads=a.threads)
  print(json.dumps({'status':'preview','path':str(path),'receipt':receipt}))
if __name__=='__main__':main()
