"""Transactional host-local optional RE-USE dependency binding, no service action."""
import argparse,hashlib,json,os,re,tempfile,uuid
from pathlib import Path

digest=lambda b:hashlib.sha256(b).hexdigest()
def current(p):return digest(p.read_bytes()) if p.is_file() else None
def atomic(p,data,absent=False):
    if not p.parent.is_dir():raise ValueError('Existing local dependency directory required')
    fd,tmp=tempfile.mkstemp(prefix='.reuse-binding-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        if absent:os.link(tmp,p);os.unlink(tmp)
        else:os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def validate(b):
    x=json.loads(b)
    if x.get('schema')!=1 or not isinstance(x.get('python'),str) or not x['python'] or not isinstance(x.get('snapshot'),str) or not x['snapshot']:raise ValueError('Incomplete RE-USE runtime binding')
    if set(x)-{'schema','python','snapshot','wslDistro','workerScript','exitLayer','lookahead'}:raise ValueError('Unexpected binding fields')
    if x.get('exitLayer',3) not in range(3,13) or x.get('lookahead',0) not in (0,1,2):raise ValueError('Official latency configuration')
    for k in ('wslDistro','workerScript'):
        if k in x and (not isinstance(x[k],str) or not x[k]):raise ValueError('Invalid runtime path')
    return x
def safe_target(stage):
    if not (stage/'assembly.json').is_file():raise ValueError('Existing private assembly required')
    p=stage/'turtle-hares/work/reuse-streaming.json'
    for part in [p,*p.parents]:
        if part==stage:break
        if part.is_symlink() or getattr(part,'is_junction',lambda:False)():raise ValueError('Linked runtime binding')
    if not p.parent.is_dir() or (p.exists() and (not p.is_file() or p.stat().st_nlink!=1)):raise ValueError('Ordinary dependency binding required')
    return p
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('action',choices=['preview','plan','apply','rollback']);p.add_argument('--stage',required=True,type=Path);p.add_argument('--data',type=Path);p.add_argument('--id')
a=p.parse_args();stage=a.stage.resolve();target=safe_target(stage);plans=stage.parent/'component-releases'
if a.action in ('preview','plan'):
    if not a.data:raise ValueError('Binding data file required')
    data=a.data.read_bytes();validate(data);before=current(target)
    rec={'id':uuid.uuid4().hex,'stage':str(stage),'before':before,'after':digest(data)}
    if a.action=='plan':
        folder=plans/('reuse-binding-'+rec['id']);folder.mkdir(parents=True,exist_ok=False)
        if before is not None:(folder/'prior').write_bytes(target.read_bytes())
        (folder/'next').write_bytes(data);(folder/'plan.json').write_text(json.dumps(rec),encoding='utf-8')
    print(json.dumps(rec if a.action=='plan' else {k:v for k,v in rec.items() if k!='id'}))
else:
    if not re.fullmatch('[0-9a-f]{32}',a.id or ''):raise ValueError('Use returned plan ID')
    folder=plans/('reuse-binding-'+a.id);rec=json.loads((folder/'plan.json').read_bytes())
    if rec['id']!=a.id or rec['stage']!=str(stage):raise ValueError('Binding plan mismatch')
    if a.action=='apply':
        if (folder/'active.json').exists() or current(target)!=rec['before']:raise ValueError('Binding changed since plan')
        data=(folder/'next').read_bytes();validate(data)
        if digest(data)!=rec['after']:raise ValueError('Binding staged bytes changed')
        atomic(target,data,absent=rec['before'] is None);assert current(target)==rec['after']
        (folder/'active.json').write_text(json.dumps({'sha256':rec['after']}),encoding='utf-8')
    else:
        if not (folder/'active.json').exists() or (folder/'restored.json').exists() or current(target)!=rec['after']:raise ValueError('Binding not current active plan')
        if rec['before'] is None:target.unlink()
        else:
            data=(folder/'prior').read_bytes()
            if digest(data)!=rec['before']:raise ValueError('Binding prior bytes changed')
            atomic(target,data)
        assert current(target)==rec['before'];(folder/'restored.json').write_text(json.dumps({'sha256':rec['before']}),encoding='utf-8')
    print(json.dumps({'action':a.action,'id':a.id,'sha256':current(target)}))
