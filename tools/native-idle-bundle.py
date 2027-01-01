"""Exact versioned Windows native reference build asset install, no live overwrite."""
from pathlib import Path
import argparse,hashlib,json,os,shutil,struct,subprocess,sys,tempfile
KEY='windows-playback-reference-idle-v1'
REL='turtle-hares/work/WindowsPlaybackReference-idle-v1/bin/Release/net9.0'
FILES={'WindowsPlaybackReference.deps.json','WindowsPlaybackReference.dll','WindowsPlaybackReference.exe','WindowsPlaybackReference.runtimeconfig.json'}
def sha(b):return hashlib.sha256(b).hexdigest()
def atomic(p,b):
 fd,tmp=tempfile.mkstemp(prefix='.native-',dir=p.parent)
 try:
  with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
  os.replace(tmp,p)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
def run(a):
 stage=a.stage.resolve();m=stage/'assembly.json';before=m.read_bytes();doc=json.loads(before)
 if not doc.get('existingPaths'):raise ValueError('Private current assembly required')
 dest=stage/REL;version=stage/'turtle-hares/work/WindowsPlaybackReference-idle-v1'
 if version.resolve()!=version or not version.is_relative_to(stage):raise ValueError('Ordinary versioned target required')
 spec=json.loads(a.manifest.read_bytes())
 if sha(a.manifest.read_bytes())!=a.manifest_sha or spec['relative']!=REL or set(spec['files'])!=FILES or sha(a.source.read_bytes())!=spec['sourceSha']:raise ValueError('Reviewed native build scope changed')
 if a.action=='rollback':
  rec=json.loads((a.receipt/'active.json').read_bytes());prior=(a.receipt/'assembly.before.json').read_bytes()
  if sha(before)!=rec['manifestAfter'] or sha(prior)!=rec['manifestBefore'] or any(sha((dest/n).read_bytes())!=h for n,h in spec['files'].items()) or set(p.name for p in dest.iterdir())!=FILES:raise ValueError('Native rollback preimage changed')
  for n in sorted(FILES):(dest/n).unlink()
  for p in (dest,dest.parent,dest.parent.parent,version):p.rmdir()
  atomic(m,prior);(a.receipt/'restored.json').write_text(json.dumps({'restored':True}),encoding='utf8');return {'restored':True}
 if version.exists() or KEY in doc.get('nativeDependencies',{}):raise ValueError('Versioned asset target exists')
 for n,h in spec['files'].items():
  f=a.build/n
  if not f.is_file() or f.is_symlink() or sha(f.read_bytes())!=h:raise ValueError('Native build asset changed')
 exe=a.build/'WindowsPlaybackReference.exe';b=exe.read_bytes();pe=struct.unpack_from('<I',b,0x3c)[0]
 if b[:2]!=b'MZ' or b[pe:pe+4]!=b'PE\0\0' or struct.unpack_from('<H',b,pe+4)[0]!=0x8664:raise ValueError('Expected x64 native apphost')
 subprocess.run([str(exe),'selftest'],check=True,capture_output=True,timeout=8,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 result={'manifestBefore':sha(before),'sourceSha':spec['sourceSha'],'files':len(FILES),'targetAbsent':True,'selftest':True}
 if a.action=='check':return result
 if a.receipt.exists():raise ValueError('New private receipt required')
 a.receipt.mkdir(parents=True);(a.receipt/'assembly.before.json').write_bytes(before)
 doc.setdefault('nativeDependencies',{})[KEY]=spec;after=(json.dumps(doc,indent=2,ensure_ascii=False)+'\n').encode()
 temp=Path(tempfile.mkdtemp(prefix='.idle-native-',dir=version.parent))
 try:
  out=temp/'bin/Release/net9.0';out.mkdir(parents=True)
  for n,h in spec['files'].items():
   shutil.copyfile(a.build/n,out/n)
   if sha((out/n).read_bytes())!=h:raise ValueError('Build asset readback mismatch')
  if os.name!='nt' or version.exists() or m.read_bytes()!=before:raise ValueError('Current native target changed')
  os.rename(temp,version);atomic(m,after)
  (a.receipt/'active.json').write_text(json.dumps({'manifestBefore':sha(before),'manifestAfter':sha(after),'sourceSha':spec['sourceSha']}),encoding='utf8')
 except BaseException:
  if version.exists() and all((dest/n).is_file() and sha((dest/n).read_bytes())==h for n,h in spec['files'].items()):
   for n in FILES:(dest/n).unlink()
   for p in (dest,dest.parent,dest.parent.parent,version):p.rmdir()
  if m.read_bytes()==after:atomic(m,before)
  raise
 finally:
  if temp.exists():
   for n in FILES:
    f=temp/'bin/Release/net9.0'/n
    if f.exists():f.unlink()
   for p in (temp/'bin/Release/net9.0',temp/'bin/Release',temp/'bin',temp):
    if p.exists():p.rmdir()
 return {**result,'active':True,'manifestAfter':sha(after)}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('action',choices=('check','install','rollback'))
 for k in ('stage','manifest','source','build','receipt','scheduler-source'):p.add_argument('--'+k,type=Path,required=True)
 p.add_argument('--manifest-sha',required=True);a=p.parse_args();sys.path.insert(0,str(a.scheduler_source.resolve()));from perception_scheduler import exclusive_resource
 with exclusive_resource(a.stage.resolve().parent/'component-release.lock') as held:
  if not held:raise RuntimeError('Another release is in progress')
  print(json.dumps(run(a),separators=(',',':')))