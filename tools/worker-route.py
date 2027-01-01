"""Private same-host handoff for a single existing independent Python worker.

Call with the installed Windows Python that supplies psutil. No service discovery,
background start at boot or changes to the worker's application state.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time
import os
import sys
import psutil

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('mode',choices=['check','activate','restore','status','inspect','drain','resume','recover'])
parser.add_argument('--stage',required=True,type=Path)
parser.add_argument('--home',required=True,type=Path)
parser.add_argument('--pid',required=True,type=int)
parser.add_argument('--wait',type=float,default=4)
a=parser.parse_args()
prior=a.home.resolve()
stage=a.stage.resolve()
base=stage/'housebot'
records=stage.parent/'routes'
records.mkdir(mode=0o700,exist_ok=True)
record=records/f'{a.pid}.json'
receipt=json.loads((stage/'assembly.json').read_bytes())
index=json.loads((Path(__file__).resolve().parents[1]/'modules/layout.json').read_bytes())
if not receipt.get('existingPaths') or receipt['unbound']:raise ValueError('Expected a bound installation')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(row):
    temporary=record.with_suffix('.pending')
    temporary.write_text(json.dumps(row,indent=2),encoding='utf8')
    os.replace(temporary,record)
def inventory():
    p=psutil.Process(a.pid)
    if p.name().lower()!='python.exe' or p.parent() is not None:raise ValueError('Use the existing supervisor for managed tasks')
    argv=p.cmdline()
    i=next(i for i,name in enumerate(argv) if name.endswith('.py'))
    f=Path(argv[i])
    if not f.is_absolute():f=(Path(p.cwd())/f).resolve()
    name=f.relative_to(prior).as_posix()
    if name.startswith('research/compile-pause-'):name='research/compile-pause-ingress/'+f.name
    key='H/'+name
    if key not in index or not (index[key].get('observed') or f.name=='appearance_index.py'):
        raise ValueError('Expected an observed home entrypoint')
    if any(any(flag in x.lower() for flag in ('--token','--password','--key','--secret','--credential','://')) for x in argv):
        raise ValueError('Use the managed service profile for this worker')
    if not Path(p.exe()).is_relative_to(prior):raise ValueError('Use existing home environment')
    return dict(old=a.pid,active=p.pid,created=p.create_time(),slot=i,exe=p.exe(),cwd=p.cwd(),
                args=argv,priority=int(p.nice()),key=key,mode='prior',original=str(f),source=sha(f),target=str(base/name))
def validate(row):
    key=row['key']
    if sha(Path(row['original']))!=index[key]['sha'] or sha(Path(row['target']))!=receipt['files'][key]:
        raise ValueError('Working source changed')
    active=psutil.Process(row['active'])
    if active.create_time()!=row['created'] or Path(active.exe())!=Path(row['exe']):raise ValueError('Worker changed')
    expected=Path(row['original'] if row['mode']=='prior' else row['target'])
    if (Path(active.cwd())/active.cmdline()[row['slot']]).resolve()!=expected.resolve():raise ValueError('Unexpected process owner')
    return active
def python_child(proc):
    children=[p for p in proc.children() if p.name().lower()!='conhost.exe']
    if len(children)!=1 or children[0].name().lower()!='python.exe':raise ValueError('Expected a single worker under the venv launcher')
    child=children[0]
    permitted=Path(row['original']).name in ('kitchen-transport-only.py','raw-snapshot-broker.py')
    direct=[p for p in child.children() if p.name().lower()!='conhost.exe']
    if direct and (not permitted or len(direct)!=1 or direct[0].name().lower()!='ffmpeg.exe'):
        raise ValueError('Worker has a dependent process. Keep its current owner.')
    return child
def stop(p):
    child=python_child(p)
    pipes=[c for c in child.children() if c.name().lower()=='ffmpeg.exe']
    if Path(row['original']).name=='appearance_index.py':
        control=p.cmdline()
        if control[-1]!='start':raise ValueError('Check the active appearance index arguments')
        control[-1]='stop'
        subprocess.run(control,cwd=p.cwd(),check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        child.terminate()
    child.wait(timeout=12)
    p.wait(timeout=12)
    for pipe in pipes:
        try:pipe.wait(timeout=2)
        except psutil.TimeoutExpired:
            if pipe.is_running() and pipe.ppid()==child.pid:
                pipe.terminate()
                pipe.wait(timeout=8)
            elif pipe.is_running():raise ValueError('Media owner changed')
def start(row,mode):
    argv=row['args'].copy()
    argv[row['slot']]=row['target'] if mode=='assembled' else row['original']
    env=dict(os.environ)
    if mode=='assembled':
        env['PYTHONPATH']=str(base/'src')+os.pathsep+env.get('PYTHONPATH','')
        env['TH_HOUSEBOT_STATE']=str(prior/'state')
    with (records/f'{a.pid}-{mode}.log').open('ab',buffering=0) as log:
        worker=subprocess.Popen(argv,executable=row['exe'],cwd=row['cwd'],env=env,stdin=subprocess.DEVNULL,
            stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW|row['priority'])
    p=psutil.Process(worker.pid)
    try:
        time.sleep(a.wait)
        if worker.poll() is not None:raise RuntimeError('Worker exited at startup')
        row.update(mode=mode,active=worker.pid,created=p.create_time(),switchedAt=time.time())
        validate(row)
        save(row)
    except Exception:
        if worker.poll() is None:stop(p)
        raise

def resume_existing(row):
    expected='drained' if a.mode=='resume' else 'assembled'
    if row.get('mode')!=expected or not record.exists():raise SystemExit('No matching '+('drain' if a.mode=='resume' else 'assembled')+' receipt')
    # Recovery is the existing single-worker resume path, but only a dead
    # recorded assembled owner may recover. Verify both source identities
    # before launching; never fabricate a drain or rewrite an old receipt.
    if sha(Path(row['target']))!=receipt['files'][row['key']]:raise SystemExit('Update receipt differs')
    if a.mode=='recover' and (sha(Path(row['original']))!=index[row['key']]['sha'] or sha(Path(row['original']))!=row['source']):raise SystemExit('Original source receipt differs')
    try:
        if psutil.Process(row['active']).create_time()==row['created']:
            raise SystemExit('Recorded worker still present')
    except psutil.NoSuchProcess:
        pass
    for proc in psutil.process_iter(['name']):
        if (proc.info['name'] or '').lower() not in ('python.exe','pythonw.exe'):continue
        try:
            cmd=proc.cmdline()
            if len(cmd)>row['slot'] and Path(cmd[row['slot']]).name==Path(row['target']).name and cmd[row['slot']+1:]==row['args'][row['slot']+1:]:
                raise SystemExit('Another matching launcher is already present')
        except (psutil.AccessDenied,psutil.NoSuchProcess):pass
    start(row,'assembled')
    print(Path(row['original']).name,row['mode'],row['active'])
    return
if a.mode=='recover':
    # Windows byte-range lock serializes concurrent recovery of the same route;
    # the OS releases it on process exit. Re-read the receipt under ownership.
    import msvcrt
    with record.with_suffix('.recover.lock').open('a+b') as gate:
        if gate.tell()==0:gate.write(b'0');gate.flush()
        gate.seek(0)
        try:msvcrt.locking(gate.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise SystemExit('Route recovery already in progress')
        try:
            if not record.exists():raise SystemExit('No matching assembled receipt')
            row=json.loads(record.read_bytes())
            resume_existing(row)
        finally:
            gate.seek(0);msvcrt.locking(gate.fileno(),msvcrt.LK_UNLCK,1)
    raise SystemExit(0)
row=json.loads(record.read_bytes()) if record.exists() else inventory()
if a.mode=='resume':
    resume_existing(row)
    raise SystemExit(0)
active=validate(row)
if a.mode in ('inspect','drain'):
    if row.get('mode')!='assembled' or not record.exists():raise SystemExit('Route not currently assembled')
    python_child(active)
    if a.mode=='drain':
        stop(active)
        row.update(mode='drained',drainedAt=time.time())
        save(row)
elif a.mode=='check':
    python_child(active)
    save(row)
elif a.mode in ('activate','restore'):
    desired='assembled' if a.mode=='activate' else 'prior'
    if desired!=row['mode']:
        original=row['mode']
        stop(active)
        try:start(row,desired)
        except Exception:
            start(row,original)
            raise RuntimeError('Returned to previous worker after startup failure')
print(Path(row['original']).name,row['mode'],row['active'])
