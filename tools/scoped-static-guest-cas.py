#!/usr/bin/env python3
# Exact existing-file Guest static CAS; sealed by scoped-static.py. No service commands or authorization changes.
import os, sys, json, hashlib, stat, tempfile, shutil
from pathlib import Path
EXPECTED=set()
H='66701bfb7cdd288a12dc15aa385c2273bba2a2771f7966d7c97649d9752e65c0'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def path(root,name):
 p=root/name
 if p.resolve(strict=True)!=p or not stat.S_ISREG(p.lstat().st_mode) or p.is_symlink():raise ValueError('Unsafe static asset '+name)
 return p
def install(stage,root,mode):
 root=Path(root).resolve(strict=True);stage=Path(stage).resolve(strict=True)
 if mode not in ('check','activate','restore'):raise ValueError('Mode')
 manifest=stage/'static-manifest.json'
 if sha(manifest)!=H:raise ValueError('Exact Guest manifest changed')
 rows=json.loads(manifest.read_bytes())
 if {r['target'] for r in rows}!=EXPECTED or len(rows)!=len(EXPECTED):raise ValueError('Scope')
 restore=mode=='restore';before='after' if restore else 'before';after='before' if restore else 'after'
 payload=stage/('rollback' if restore else 'static-payload')
 for r in rows:
  n=r['target'];a,b=path(root,n),path(payload,n)
  if sha(a)!=r[before] or sha(b)!=r[after]:raise ValueError('Guest CAS '+n)
 if mode=='check':return {'mode':mode,'files':len(rows)}
 backup=stage/'rollback'
 if not restore:
  backup.mkdir(mode=0o700)
  for r in rows:
   n=r['target'];p=backup/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path(root,n),p)
   if sha(p)!=r['before']:raise ValueError('Backup hash')
 def swap(source,target,want):
  st=target.lstat();name=None
  try:
   with tempfile.NamedTemporaryFile(dir=target.parent,prefix=target.name+'.static-release-',delete=False) as f:
    name=Path(f.name);f.write(source.read_bytes());f.flush();os.fsync(f.fileno());os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));os.fchown(f.fileno(),st.st_uid,st.st_gid)
   os.replace(name,target);name=None
   if sha(target)!=want:raise ValueError('Guest output hash')
  finally:
   if name is not None and name.exists():name.unlink()
 changed=[]
 try:
  for r in rows:
   n=r['target'];changed.append(r);swap(path(payload,n),path(root,n),r[after])
 except Exception:
  for r in reversed(changed):
   n=r['target'];source=stage/('static-payload' if restore else 'rollback');swap(path(source,n),path(root,n),r[before])
  raise
 return {'mode':mode,'files':len(rows)}
if __name__=='__main__':print(json.dumps(install(*sys.argv[1:])))

