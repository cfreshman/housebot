"""Rebase existing script references only. Pairings, data roots and model selections stay in place."""
from pathlib import Path
import argparse,os,json,hashlib,ast
from shutil import copy2
arg=argparse.ArgumentParser()
arg.add_argument('--home',required=True,type=Path)
arg.add_argument('--stage',required=True,type=Path)
arg.add_argument('--configuration',required=True,type=Path)
arg.add_argument('--backup',required=True,type=Path)
arg.add_argument('action',choices=('check','activate','restore'))
a=arg.parse_args()
s=a.stage.resolve()
h=a.home.resolve()
receipt=json.loads((s/'assembly.json').read_bytes())
folder=a.backup.resolve()/'paths'
if folder.is_relative_to(Path(__file__).resolve().parents[1]):raise ValueError('Use the operator backup directory')
folder.mkdir(mode=0o700,exist_ok=True)
def sha(b):return hashlib.sha256(b).hexdigest()
changes=[]
for name in ('neutrino-decision-config.json','config.json'):
    file=a.configuration/name
    data=file.read_bytes()
    baseline=folder/name
    if not baseline.exists():
        if a.action=='restore':raise ValueError('No previous profile')
        copy2(file,baseline)
    prior=json.loads(baseline.read_bytes())
    current=json.loads(data)
    mapped=dict(current)
    n=0
    for key,value in prior.items():
        if not isinstance(value,str) or not key.lower().endswith('script') or not value.endswith('.py'):continue
        entry=Path(value)
        if not entry.is_relative_to(h):continue
        rel=entry.relative_to(h)
        new=s/'housebot'/rel
        if not new.is_file() or sha(new.read_bytes())!=receipt['files']['H/'+rel.as_posix()]:
            raise ValueError('Missing executable input '+rel.name)
        ast.parse(new.read_text(encoding='utf-8-sig'))
        if Path(current[key]) not in (entry,new):raise ValueError('Script path changed independently')
        mapped[key]=value if a.action=='restore' else new.as_posix()
        n+=1
    changes.append((file,data,mapped,n))
for file,data,mapped,n in changes:
    if a.action!='check' and json.loads(data)!=mapped:
        if data!=file.read_bytes():raise ValueError('Configuration changed during transfer')
        temp=folder/(file.name+'.candidate')
        temp.write_text(json.dumps(mapped,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        # Replace on the original volume. Never overwrite a concurrently changed document.
        import tempfile
        fd,tmp=tempfile.mkstemp(prefix='.housebot-paths-',suffix='.tmp',dir=file.parent)
        with os.fdopen(fd,'wb') as out:
            out.write(temp.read_bytes());out.flush();os.fsync(out.fileno())
        if data!=file.read_bytes():raise ValueError('Operator configuration moved')
        if os.name=='nt':
            import ctypes
            if not ctypes.windll.kernel32.ReplaceFileW(str(file),str(tmp),None,0,None,None):
                raise ctypes.WinError()
        else:os.replace(tmp,file)
        if json.loads(file.read_bytes())!=mapped:raise ValueError('Readback differs')
    print(a.action,file.name,n,'script paths. All non-script fields retained.')
