"""Review-only exact Kiosk Unified display transaction.

No production CLI or owner launcher. The normal current Kiosk owner adapter
must be independently reviewed before any live use; it must not stop the TV
window controller, media capture or intercom. This helper only replaces the
three named Kiosk files and restores exact bytes on readiness failure.
"""
from pathlib import Path
import hashlib,os,tempfile
SCOPE=('server.py','web/index.html','web/controller.js')
sha=lambda data:hashlib.sha256(data).hexdigest()
def paths(root):
 root=Path(root).resolve(strict=True);out={}
 for n in SCOPE:
  p=root/n
  if not p.is_file() or p.resolve(strict=True)!=p or not p.is_relative_to(root) or p.stat().st_nlink!=1:raise ValueError('Expected ordinary Kiosk source')
  out[n]=p
 return out

def atomic(path,body):
 mode=path.stat().st_mode;fd,tmp=tempfile.mkstemp(prefix='.kiosk-release-',dir=path.parent)
 try:
  with os.fdopen(fd,'wb') as f:f.write(body);f.flush();os.fsync(f.fileno())
  os.chmod(tmp,mode);os.replace(tmp,path)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)

def plan(root,before_after,candidates):
 if set(before_after)!=set(SCOPE) or set(candidates)!=set(SCOPE):raise ValueError('Exact Kiosk display scope required')
 old={n:p.read_bytes() for n,p in paths(root).items()}
 for n in SCOPE:
  if sha(old[n])!=before_after[n]['before'] or sha(candidates[n])!=before_after[n]['after']:raise ValueError('Kiosk source mismatch')
 return {'before':old,'after':dict(candidates),'hashes':before_after}

def execute(root,review,owner,*,rollback=False,active=None):
 if rollback and not active:raise ValueError('Active receipt required')
 p=paths(root);old=review['after' if rollback else 'before'];new=review['before' if rollback else 'after']
 for n in SCOPE:
  if p[n].read_bytes()!=old[n]:raise ValueError('Kiosk preimage has changed')
 incumbent=owner.inspect()
 if not incumbent['ready'] or not incumbent['idle']:raise ValueError('Kiosk owner busy or unavailable')
 if rollback and incumbent!=active['owner']:raise ValueError('Kiosk owner changed')
 stopped=False;replacement=None;changed=[]
 try:
  owner.drain(incumbent);stopped=True;owner.assert_stopped()
  for n in SCOPE:
   if p[n].read_bytes()!=old[n]:raise ValueError('Kiosk source changed during drain')
   atomic(p[n],new[n]);changed.append(n)
  replacement=owner.resume(incumbent);r=owner.inspect()
  if r!=replacement or not r['ready'] or not r['idle'] or r['binding']!=incumbent['binding']:raise ValueError('Kiosk owner readiness/binding failed')
  if any(p[n].read_bytes()!=new[n] for n in SCOPE):raise ValueError('Kiosk postimage changed')
  return {'owner':r,'hashes':{n:sha(new[n]) for n in SCOPE},'restored':rollback}
 except BaseException:
  if replacement is not None:owner.drain(replacement)
  owner.assert_stopped()
  for n in reversed(changed):
   if p[n].read_bytes()!=new[n]:raise RuntimeError('Cannot safely restore changed Kiosk source')
   atomic(p[n],old[n])
  if stopped:
   restored=owner.resume(incumbent)
   if not restored['ready'] or restored['binding']!=incumbent['binding']:raise RuntimeError('Normal owner recovery unverified')
  raise


def execute_static_index(root,review,owner,served,background,*,rollback=False,active=None):
 """Index-only CAS for a running, unchanged background Kiosk owner."""
 p=paths(root);old=review['after' if rollback else 'before'];new=review['before' if rollback else 'after'];index='web/index.html'
 if [n for n in SCOPE if old[n]!=new[n]]!=[index]:raise ValueError('Only the exact index may use the static path')
 if any(p[n].read_bytes()!=old[n] for n in SCOPE):raise ValueError('Static preimage changed')
 incumbent=owner.inspect()
 if not incumbent['ready'] or not incumbent['idle'] or not background():raise ValueError('Kiosk background unavailable or busy')
 if rollback and (not active or incumbent!=active['owner']):raise ValueError('Static owner changed')
 if served()!= {n:sha(old[n]) for n in SCOPE if n.endswith(('.html','.js'))}:raise ValueError('Served preimage changed')
 try:
  atomic(p[index],new[index])
  if owner.inspect()!=incumbent or not background() or served()!= {n:sha(new[n]) for n in SCOPE if n.endswith(('.html','.js'))} or any(p[n].read_bytes()!=new[n] for n in SCOPE):raise RuntimeError('Static verification failed')
 except BaseException:
  if p[index].read_bytes()==new[index]:atomic(p[index],old[index])
  if p[index].read_bytes()!=old[index] or served()!= {n:sha(old[n]) for n in SCOPE if n.endswith(('.html','.js'))}:raise RuntimeError('Exact static restoration unverified')
  raise
 return {'owner':incumbent,'hashes':{n:sha(new[n]) for n in SCOPE},'restored':rollback,'serverRestart':False}
