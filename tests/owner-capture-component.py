from pathlib import Path
import json,hashlib,subprocess,sys,shutil,tempfile
s=Path(__file__).resolve().parents[1]
fixture=tempfile.TemporaryDirectory(prefix='hb-home-component-');d=Path(fixture.name)
r=d/'repo'; l=d/'original'; h=d/'installation'/'build'; route=h/'housebot'/'research'/'housebot-app-stage'
sha=lambda b:hashlib.sha256(b).hexdigest()
def put(f,x):
 f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(x if isinstance(x,bytes) else x.encode())
def js(f,x):put(f,json.dumps(x))
for f in (s/'tools').iterdir():
 if f.suffix=='.py':put(r/'tools'/f.name,f.read_bytes())
put(r/'src/housebot/runtime/perception_scheduler.py',(s/'src/housebot/runtime/perception_scheduler.py').read_bytes())
prefix='H/research/housebot-app-stage/'; k=prefix+'room-capture-store.mjs'; new=prefix+'room-capture-partial.mjs'
old=b'export const version=1;\n'; after=b'import {fixture} from "./room-capture-partial.mjs";export const version=fixture;\n'; helper=b'export const fixture=2;\n'; paired=b'export const pairing=1;\n'
put(l/k[2:],old);put(route/'room-capture-store.mjs',old);put(route/'publisher-entry.mjs',b'owner unchanged');put(route/'housebot-pairing.mjs',paired);put(route/'unchanged.txt',b'untouched')
template='modules/owner/housebot-app/room-capture-store.mjs'; helperPath='modules/owner/housebot-app/room-capture-partial.mjs';put(r/template,after);put(r/helperPath,helper)
js(r/'modules/layout.json',{k:{'file':template,'sha':sha(old)}});js(r/'modules/links.json',{});js(r/'modules/additions.json',{new:helperPath})
js(h/'assembly.json',{'files':{k:sha(old),prefix+'housebot-pairing.mjs':sha(paired)},'external':{},'existingPaths':True,'unbound':[]})
# Local generated lifecycle stand-in only; it verifies ordinary route files, exact owner generation, and readiness. No real process or credentials.
put(r/'tools/owner-publisher-refresh.ps1',r'''param($Installation,$ExistingHome,$ExistingPlatform,$Backup,$Mode,$ExpectedPid)
$ErrorActionPreference='Stop'
$f=Join-Path $Installation 'fixture-owner.json';$dir=Join-Path $Installation 'housebot/research/housebot-app-stage'
$s=Get-Content $f -Raw|ConvertFrom-Json
if($Mode -eq 'Inspect'){
 if(!$s.running){throw 'fixture owner offline'}
 @{pid=$s.pid;started=('gen-'+$s.pid);programHash=(Get-FileHash (Join-Path $dir 'publisher-entry.mjs')).Hash;pairingHash=(Get-FileHash (Join-Path $dir 'housebot-pairing.mjs')).Hash;registryHash='fixture';media=$false;route='fixture-owner'}|ConvertTo-Json -Compress;return
}
if($Mode -eq 'Drain'){if(!$s.running -or $s.pid -ne [int]$ExpectedPid){throw 'wrong owner'};$s.running=$false;$s|ConvertTo-Json|Set-Content $f;@{drained=$true}|ConvertTo-Json -Compress;return}
if($Mode -eq 'Resume'){if($s.running){throw 'duplicate fixture owner'};$s.running=$true;$s.pid++;$s|ConvertTo-Json|Set-Content $f;@{active=$s.pid;phase='connected'}|ConvertTo-Json -Compress;return}
throw 'unsupported fixture mode'
''')
js(h/'fixture-owner.json',{'running':True,'pid':100})
def run(*args,ok=True):
 q=subprocess.run([sys.executable,'-B',str(r/'tools/component-release.py'),*args,'--stage',str(h),'--home',str(l)],capture_output=True,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
 if ok and q.returncode:raise Exception(q.stderr[-1200:])
 if not ok and not q.returncode:raise Exception('expected scope refusal')
 return q.stdout
run('preview',new,ok=False);run('preview',k,ok=False)
plan=json.loads(run('plan',k,new))['plan'];run('apply','--id',plan)
assert (route/'room-capture-store.mjs').read_bytes()==after and (route/'room-capture-partial.mjs').read_bytes()==helper and (route/'unchanged.txt').read_bytes()==b'untouched'
run('rollback','--id',plan)
assert (route/'room-capture-store.mjs').read_bytes()==old and not (route/'room-capture-partial.mjs').exists() and (route/'housebot-pairing.mjs').read_bytes()==paired and (route/'unchanged.txt').read_bytes()==b'untouched'
assert (l/k[2:]).read_bytes()==old
print(json.dumps({'passed':True,'exactApply':True,'exactRollback':True,'newFileRemoved':True,'originalAndPairingUntouched':True,'scopeRefusals':2,'fixtureOwnerGenerations':json.loads((h/'fixture-owner.json').read_bytes())['pid']-100,'realProcessesChanged':0}))


fixture.cleanup()
