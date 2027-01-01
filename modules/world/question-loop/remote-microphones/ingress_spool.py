"""Durable D hot tier -> E cold archive for CLOSED source-specific hourly shards.

No transfer modifies legacy data. Source file is removed only after an exact hash-
verified durable copy is published. Live readers can resolve either while migrating.
"""
import hashlib,os,shutil,time,sqlite3,re,ctypes,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import sensor_archive as archive
CHUNK=1024*1024
def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  while b:=f.read(CHUNK):h.update(b)
 return h.hexdigest()
def capacity(spool,limit,reserve):
 spool.mkdir(parents=True,exist_ok=True)
 total=0
 base=spool/'by-source'
 if base.is_dir():
  for source in base.iterdir():
   if not source.is_dir() or not re.fullmatch('[a-z][a-z0-9-]{0,63}',source.name) or not source.resolve().is_relative_to(spool.resolve()):continue
   for p in source.iterdir():
    if p.is_file() and re.fullmatch(r'sensor-\d{10}\.sqlite(?:-wal|-shm)?',p.name):
     try:total+=p.stat().st_size
     except OSError:pass
 free=shutil.disk_usage(spool).free
 return {'usedBytes':total,'limitBytes':limit,'freeBytes':free,'minimumFreeBytes':reserve,
         'blocked': total>=limit or free<reserve,'remainingSpoolBytes':max(0,limit-total),'nearCapacity':total>=limit*.8 or free<reserve*1.25}
def publish(tmp,dst):
 # Atomic non-overwriting same-volume rename; Windows write-through forces the move before return.
 if os.name=='nt':
  kernel=ctypes.WinDLL('kernel32',use_last_error=True)
  move=kernel.MoveFileExW;move.argtypes=[ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.c_uint32];move.restype=ctypes.c_int
  if not move(str(tmp),str(dst),0x8):raise OSError(ctypes.get_last_error(),'cold archive atomic publish failed')
 else:
  os.link(tmp,dst)
  dirfd=os.open(dst.parent,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
  try:os.fsync(dirfd)
  finally:os.close(dirfd)
  tmp.unlink()
def migrate_one(state,source,now=None):
 now=time.time() if now is None else now
 spool=archive.spool_policy(state);cold=archive.policy(state)
 if spool is None or cold is None:return {'status':'disabled'}
 hot=archive.source_shard(spool[0],source);dest=archive.source_shard(cold,source)/'cold-ingress'
 if not dest.resolve().is_relative_to(cold.resolve()):raise ValueError('invalid cold path')
 dest.mkdir(parents=True,exist_ok=True)
 for src in sorted(hot.glob('sensor-*.sqlite')):
  match=archive.PAT.fullmatch(src.name)
  # Never checkpoint/copy a live hour. Grace exceeds any bounded transport batch.
  if not match or (int(match[1])+1)*archive.HOUR>now-120:continue
  if src.resolve().parent!=hot.resolve():continue
  dst=dest/src.name
  if dst.resolve().parent!=dest.resolve():continue
  tmp=dest/(src.name+'.partial')
  if tmp.resolve().parent!=dest.resolve():continue
  try:
   with sqlite3.connect(src,timeout=1) as d:
    outcome=d.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
   d.close()
   wal=Path(str(src)+'-wal')
   if outcome[0] or (wal.exists() and wal.stat().st_size):return {'status':'busy','partition':src.name}
   sha=digest(src);size=src.stat().st_size
   if dst.exists():
    if dst.stat().st_size!=size or digest(dst)!=sha:return {'status':'collision','partition':src.name}
   else:
    if shutil.disk_usage(dest).free<size:return {'status':'cold-space-insufficient','partition':src.name,'requiredBytes':size}
    # A prior partial was never published; verify source and safely replace only this exact temp file.
    with src.open('rb') as input,tmp.open('wb') as output:
     shutil.copyfileobj(input,output,CHUNK);output.flush();os.fsync(output.fileno())
    if tmp.stat().st_size!=size or digest(tmp)!=sha:return {'status':'copy-verify-failed','partition':src.name}
    publish(tmp,dst)
   with dst.open('r+b') as copied:os.fsync(copied.fileno())
   # Validate cold and unchanged hot file again before removing only this verified identical duplicate.
   if dst.stat().st_size!=size or digest(dst)!=sha or digest(src)!=sha:return {'status':'final-verify-failed','partition':src.name}
   if src.resolve().parent!=hot.resolve() or not archive.PAT.fullmatch(src.name):return {'status':'unsafe-source'}
   try:src.unlink()
   except OSError:return {'status':'verified-copy-hot-still-open','partition':src.name,'bytes':size}
   # Removed only after checkpoint and verified copy; empty sidecars are not primary media.
   for suffix in ('-wal','-shm'):
    side=Path(str(src)+suffix)
    if side.resolve().parent==hot.resolve() and side.exists():
     try:side.unlink()
     except OSError:pass
   return {'status':'migrated','partition':src.name,'bytes':size,'sha256':sha}
  except (OSError,sqlite3.Error) as e:return {'status':'retry','partition':src.name,'error':type(e).__name__}
 return {'status':'no-closed-hours'}
