import os,sys,json,subprocess,hashlib,base64,re
from pathlib import Path
lock=Path('names-release.json')
assert hashlib.sha256(lock.read_bytes()).hexdigest()=='df65a319aca400f9daa1a868bcffa87459d8f7e7606a22071a40a68710fae7f7'
m=json.loads(lock.read_bytes())
assert sys.argv[1:] in [['preflight'],['apply']]
if sys.argv[1]=='apply':
 for f in m['local']:assert hashlib.sha256(Path(f['path']).read_bytes()).hexdigest()==f['after']
 assert json.loads(Path('receipts/box-activation.json').read_bytes())['status']=='verified'
for f in m['remote']:
 data=Path(f['source']).read_bytes();assert hashlib.sha256(data).hexdigest()==f['after']
 f['data']=base64.b64encode(data).decode()
script=Path('../shared-room-camera-stage/deploy-shared-room-statics.py').read_text()
script=script[:script.index('def verify_http(')]+"""
assert socket.gethostname()=='turtle-hares' and ROOT.resolve()==ROOT
files=PAYLOAD
assert [f['name'] for f in files]==['sensor/device-names.mjs','sensor/sensors.mjs','app.mjs','sensor/style.css','sensor/app.mjs','sensor/index.html','sensor/worker.js']
for f in files:
 p=ROOT/f['name'];assert p.parent.resolve()==p.parent
 check(p,f['before'] or 'ABSENT')
 assert sha(base64.b64decode(f['data']))==f['after']
print('Verified seven static preimages')
if PREFLIGHT:raise SystemExit(0)
backup=pathlib.Path('/var/backups')/('housebot-sensor-names-df65a319ac-'+uuid.uuid4().hex[:9])
backup.mkdir(mode=0o700)
meta={}
for f in files:
 p=ROOT/f['name'];st=(p if f['before'] else ROOT/'app.mjs').stat();meta[p]=(st.st_mode&0o777,st.st_uid,st.st_gid)
 if f['before']:
  b=backup/f['name'];b.parent.mkdir(exist_ok=True)
  with b.open('xb') as out:out.write(p.read_bytes());out.flush();os.fsync(out.fileno())
  check(b,f['before'])
changed=[]
try:
 for f in files:
  p=ROOT/f['name'];check(p,f['before'] or 'ABSENT');install(p,base64.b64decode(f['data']),*meta[p]);changed.append(f);check(p,f['after'])
 for f in files:
  suffix={'sensor/style.css':'sensor/style.css?v=10','sensor/sensors.mjs':'sensor/sensors.mjs?v=26','sensor/app.mjs':'sensor/app.mjs?v=26','sensor/index.html':'sensor/','app.mjs':'app.mjs?v=2026.12.30.owner3'}.get(f['name'],f['name'])
  with urllib.request.urlopen(ORIGIN+'/housebot/'+suffix,timeout=10) as r:assert r.status==200 and sha(r.read())==f['after'],f['name']
 print(json.dumps(dict(status='live',backup=str(backup),post=[f['after'] for f in files])))
except BaseException as e:
 for f in reversed(changed):
  p=ROOT/f['name'];check(p,f['after'])
  if f['before']:
   b=backup/f['name'];check(b,f['before']);install(p,b.read_bytes(),*meta[p]);check(p,f['before'])
  else:p.unlink()
 print('rolled back',repr(e),backup);raise SystemExit(1)
""".replace('PAYLOAD',repr(m['remote'])).replace('PREFLIGHT',str(sys.argv[1]=='preflight'))
ssh_target=os.environ.get('HOUSEBOT_SENSOR_NAMES_SSH_TARGET','')
if not re.fullmatch(r'[A-Za-z0-9._-]+@[A-Za-z0-9][A-Za-z0-9.:-]*',ssh_target):raise ValueError('Set HOUSEBOT_SENSOR_NAMES_SSH_TARGET in the operator environment')
q=subprocess.run(['ssh.exe','-o','BatchMode=yes','-o','ConnectTimeout=8','-o','StrictHostKeyChecking=yes',ssh_target,'python3 -'],input=script.encode(),capture_output=True,timeout=110)
result=(q.stdout+q.stderr).decode(errors='replace')
Path('receipts/remote-'+sys.argv[1]+'.txt').write_text(result)
print(result[:410]);sys.exit(q.returncode)
