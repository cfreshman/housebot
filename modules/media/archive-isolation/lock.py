"""Read-only deployment preflight. Only the isolated stage is written."""
from pathlib import Path
import hashlib,json,sys,ast,subprocess,time
stage=Path(__file__).resolve().parent;target=stage.parent/'ipad-sensor-stage'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()if p.exists()else None
files=[]
for name in ('browser_archive_outbox.py','browser_sensor_ingest.py','sensor-publisher.mjs'):
 before=stage/'before'/name;new=stage/'candidate'/name;dest=target/name
 assert new.is_file() and not dest.is_symlink() and sha(before)==sha(dest),name
 if name.endswith('.py'):ast.parse(new.read_text())
 else:subprocess.run(['node','--check',str(new)],check=True)
 files.append(dict(destination=str(dest),source=str(new),backup=str(before)if before.exists()else None,preimage=sha(before),candidate=sha(new)))
receipts=[json.loads((stage/'runs'/n/'verified.json').read_text())for n in ['baseline01','final01','errors01','crash01','crash18']]
for r in receipts[2:]:
 assert r['confirmedNativePackets']==r['acks'] and r['pending']==r['uncommitted']==r['gapCount']==r['duringStops']==0 and r['sourceEpochs']==r['wireEpochs']==1
assert receipts[0]['workerFailed'] and receipts[-1]['reported']['stalled']
assert sha(target/'sensor-publisher-entry.mjs')==sha(stage/'before/sensor-publisher-entry.mjs')
m=dict(status='staged-not-deployed',scope='Box sensor publisher and its owned archive child only',files=files,entry=sha(target/'sensor-publisher-entry.mjs'),tests=receipts)
path=stage/'RELEASE-LOCK.json'
if path.exists():assert json.loads(path.read_text())==m
else:path.write_text(json.dumps(m,indent=2))
for f in files:print(Path(f['destination']).name,(f['preimage']or'new')[:12],f['candidate'][:12])
print('manifest',sha(path))

