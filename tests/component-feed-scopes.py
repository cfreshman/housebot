from pathlib import Path
import json,hashlib,subprocess,sys,tempfile
s=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[1];candidate=Path(__file__).resolve().parents[1]/'tools/component-release.py'
sha=lambda b:hashlib.sha256(b).hexdigest()
def put(f,x):
 f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(x if isinstance(x,bytes) else x.encode())
def js(f,x):put(f,json.dumps(x))
with tempfile.TemporaryDirectory(prefix='hb-feed-named-release-') as temp:
 d=Path(temp);r=d/'repo';l=d/'original';h=d/'installation'/'build'
 for f in (s/'tools').iterdir():
  if f.suffix=='.py':put(r/'tools'/f.name,f.read_bytes())
 put(r/'tools/component-release.py',candidate.read_bytes())
 put(r/'src/housebot/runtime/perception_scheduler.py',(s/'src/housebot/runtime/perception_scheduler.py').read_bytes())
 prefix='H/research/housebot-app-stage/';owner=[prefix+x for x in ('housebot-pairing.mjs','publisher-entry.mjs','guest-owner-requester.mjs')]
 guest='H/research/spectate/guest-full-stage/guest-read-worker.livekit-integration.candidate.mjs'
 keys=owner+[guest];layout={};before={};after={}
 for j,k in enumerate(keys):
  before[k]=f'export const version={j};\n'.encode();after[k]=f'export const version={j+10};\n'.encode()
  f='modules/generated/'+Path(k).name;put(r/f,after[k]);put(l/k[2:],before[k]);put(h/'housebot'/k[2:],before[k]);layout[k]={'file':f,'sha':sha(before[k])}
 put(h/'housebot/research/housebot-app-stage/unchanged.txt','untouched')
 js(r/'modules/layout.json',layout);js(r/'modules/links.json',{});js(r/'modules/additions.json',{})
 js(h/'assembly.json',{'files':{k:sha(v)for k,v in before.items()},'external':{},'existingPaths':True,'unbound':[]})
 # Existing ordinary component lifecycle interface; generated process receipts only.
 ownerScript=r'''param($Installation,$ExistingHome,$ExistingPlatform,$Backup,$Mode,$ExpectedPid)
$ErrorActionPreference='Stop'
$f=Join-Path $Installation 'fixture-owner.json';$dir=Join-Path $Installation 'housebot/research/housebot-app-stage'
$s=Get-Content $f -Raw|ConvertFrom-Json
if($Mode -eq 'Inspect'){@{pid=$s.pid;started=('gen-'+$s.pid);programHash=(Get-FileHash (Join-Path $dir 'publisher-entry.mjs')).Hash;pairingHash=(Get-FileHash (Join-Path $dir 'housebot-pairing.mjs')).Hash;registryHash='fixture';media=$false;route='fixture-owner'}|ConvertTo-Json -Compress;return}
if($Mode -eq 'Drain'){if(!$s.running -or $s.pid -ne [int]$ExpectedPid){throw 'wrong owner'};$s.running=$false;$s|ConvertTo-Json|Set-Content $f;@{drained=$true}|ConvertTo-Json -Compress;return}
if($Mode -eq 'Resume'){if($s.running){throw 'duplicate fixture owner'};$s.running=$true;$s.pid++;$s|ConvertTo-Json|Set-Content $f;@{active=$s.pid;phase='connected'}|ConvertTo-Json -Compress;return}
throw 'unsupported fixture mode'
'''
 guestScript=r'''param($Installation,$ExistingHome,$Backup,$Mode,$ExpectedPid)
$ErrorActionPreference='Stop'
$f=Join-Path $Installation 'fixture-guest.json';$dir=Join-Path $Installation 'housebot/research/spectate/guest-full-stage';$s=Get-Content $f -Raw|ConvertFrom-Json
if($Mode -eq 'Inspect'){@{pid=$s.pid;started=('gen-'+$s.pid);programHash=(Get-FileHash (Join-Path $dir 'guest-read-worker.livekit-integration.candidate.mjs')).Hash;route='fixture-guest';mediaChildren=@()}|ConvertTo-Json -Compress;return}
if($Mode -eq 'Drain'){if(!$s.running -or $s.pid -ne [int]$ExpectedPid){throw 'wrong guest'};$s.running=$false;$s|ConvertTo-Json|Set-Content $f;@{drained=$true}|ConvertTo-Json -Compress;return}
if($Mode -eq 'Resume'){if($s.running){throw 'duplicate fixture guest'};$s.running=$true;$s.pid++;$s|ConvertTo-Json|Set-Content $f;@{active=$s.pid;phase='connected'}|ConvertTo-Json -Compress;return}
throw 'unsupported fixture mode'
'''
 put(r/'tools/owner-publisher-refresh.ps1',ownerScript);put(r/'tools/guest-route.ps1',guestScript);js(h/'fixture-owner.json',{'running':True,'pid':100});js(h/'fixture-guest.json',{'running':True,'pid':200})
 def run(*args,ok=True):
  q=subprocess.run([sys.executable,'-B',str(r/'tools/component-release.py'),*args,'--stage',str(h),'--home',str(l)],capture_output=True,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
  if ok and q.returncode:raise Exception(q.stderr[-1600:])
  if not ok and not q.returncode:raise Exception('expected scope refusal')
  return q.stdout
 run('preview',owner[0],owner[2],ok=False);run('preview',*owner,guest,ok=False)
 for scope,which in [(owner,'owner'),([owner[2]],'owner'),([owner[1],owner[2]],'owner'),([guest],'guest')]:
  plan=json.loads(run('plan',*scope))['plan'];run('apply','--id',plan)
  assert all((h/'housebot'/k[2:]).read_bytes()==after[k]for k in scope)
  assert all((h/'housebot'/k[2:]).read_bytes()==before[k]for k in keys if k not in scope)
  run('rollback','--id',plan)
  assert all((h/'housebot'/k[2:]).read_bytes()==before[k]for k in keys)
 assert json.loads((h/'fixture-owner.json').read_bytes())['pid']==106 and json.loads((h/'fixture-guest.json').read_bytes())['pid']==202
 assert (h/'housebot/research/housebot-app-stage/unchanged.txt').read_text()=='untouched'
 print('PASS normal component CLI exact owner3, owner requester1, owner announcements2 and guest1 plan/apply/rollback, partial+combined refused, unrelated bytes unchanged, independent fixture lifecycles')
