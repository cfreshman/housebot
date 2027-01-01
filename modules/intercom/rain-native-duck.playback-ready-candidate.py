"""Direct-program duck control. Numeric per-stream native volume only; never reads PCM or changes a hardware sink/master. Explicit lease expires locally if control disappears."""
import argparse,json,os,pathlib,signal,subprocess,time,math
HOME=pathlib.Path.home();LEASE=HOME/'.housebot-program-duck.json';INTERCOM_LEASE=HOME/'.housebot-intercom-playback-duck.json';RECEIPT=HOME/'.housebot-program-duck-receipt.json';ROUTE=HOME/'.housebot-group-routing.json'
STOP=False

def call(*args):return subprocess.check_output(['pactl',*args],text=True,timeout=2).strip()
def rows(run,what):return json.loads(run('-f','json','list',what))
def atomic(path,data):
 p=path.with_suffix('.tmp');fd=os.open(p,os.O_CREAT|os.O_WRONLY|os.O_TRUNC,0o600)
 with os.fdopen(fd,'w') as f:json.dump(data,f);f.flush();os.fsync(f.fileno())
 os.replace(p,path)
def read(path,default=None):
 try:return json.loads(path.read_text())
 except (OSError,ValueError):return default

def client_info(client_id):
 data=json.loads(subprocess.check_output(['pw-dump',str(client_id)],text=True,timeout=2))
 found=[x for x in data if x.get('id')==client_id and x.get('type')=='PipeWire:Interface:Client']
 return found[0].get('info',{}).get('props',{}) if len(found)==1 else {}
class ProgramIdentity:
 def __init__(self,lookup=client_info,proc_root=pathlib.Path('/proc')):self.lookup=lookup;self.proc_root=proc_root;self.cache={}
 def __call__(self,properties):
  serial=properties.get('object.serial');cid=properties.get('client.id');cachekey=(str(serial),str(cid))
  if cachekey in self.cache:return self.cache[cachekey]
  try:
   p=dict(properties);pid=int(p.get('application.process.id',0));name=p.get('application.name','')
   if pid<=0:
    assert serial is not None and cid is not None
    props=self.lookup(int(cid));assert props.get('application.name')==name or props.get('application.process.binary')=='mpv'
    pid=int(props.get('pipewire.sec.pid',props.get('application.process.id',0)));assert pid>0
    assert int(props.get('pipewire.sec.uid',os.getuid()))==os.getuid()
   proc=self.proc_root/str(pid);assert proc.stat().st_uid==os.getuid();exe=os.path.basename(os.readlink(proc/'exe'))
   result=None
   if name=='Spotify' and properties.get('node.name')=='spotify' and exe=='soloist':result='spotify'
   elif exe=='mpv':
    args=(proc/'cmdline').read_bytes().split(b'\0');paths=[os.fsdecode(x.split(b'=',1)[1]) for x in args if x.startswith(b'--input-ipc-server=')]
    if len(paths)==1 and pathlib.Path(paths[0]).name in ('webcast-mpv.sock','radio-mpv.sock'):
     result='webcast' if pathlib.Path(paths[0]).name.startswith('webcast') else 'radio'
   if len(self.cache)>256:self.cache.clear()
   if serial is not None:self.cache[cachekey]=result
   return result
  except (OSError,ValueError,AssertionError,subprocess.SubprocessError):return None
exact_program=ProgramIdentity()

def ident(row):
 p=row.get('properties',{});return [str(row['index']),str(p.get('object.serial','')),str(p.get('application.process.id','')),str(p.get('client.id','')),str(p.get('application.name',''))]
def raw(row):return [int(x['value']) for x in row.get('volume',{}).values()]
def key(row):return json.dumps(ident(row),separators=(',',':'))
def select_program(rows_,physical_index,classify=exact_program):return [x for x in rows_ if x.get('sink')==physical_index and classify(x.get('properties',{})) and raw(x)]
def lease_active(lease,now):
 return bool(lease and lease.get('schema')==1 and lease.get('active') is True and isinstance(lease.get('expiresMonotonicNs'),int) and now<lease['expiresMonotonicNs']<=now+3_000_000_000)
def volume_at(values,amplitude):return [max(0,min(v,round(v*amplitude**(1/3)))) for v in values]

class NativeDuck:
 def __init__(self,run=call,receipt=RECEIPT,classify=exact_program,clock=time.monotonic_ns):
  self.run=run;self.receipt=receipt;self.classify=classify;self.clock=clock;self.entries={};self.gain=1.;self.at=clock();self.target=1.;self.startGain=1.;self.startAt=self.at;self.duration=1;self.load_restore()
 def load_restore(self):
  old=read(self.receipt,{}) or {};self.entries=old.get('entries',{});self.restore()
 def persist(self):atomic(self.receipt,{'schema':1,'entries':self.entries})
 def set_volume(self,row,values):self.run('set-sink-input-volume',str(row['index']),*[str(v) for v in values])
 def restore(self):
  if not self.entries:return
  current={key(x):x for x in rows(self.run,'sink-inputs')}
  for k,e in list(self.entries.items()):
   row=current.get(k)
   if row and raw(row) in (e.get('applied'),e.get('previousApplied')) and raw(row)!=e.get('baseline') and self.classify(row.get('properties',{})):
    self.set_volume(row,e['baseline'])
   self.entries.pop(k,None);self.persist()
 def tick(self,active,physical_index):
  now=self.clock();t=max(0.,min(1.,(now-self.startAt)/max(1,self.duration)));self.gain=self.startGain+(self.target-self.startGain)*t
  target=10**(-12/20) if active else 1.
  if target!=self.target:self.startGain=self.gain;self.startAt=now;self.target=target;self.duration=75_000_000 if active else 250_000_000
  if self.target==1 and abs(self.gain-1)<1e-9:
   self.gain=1.;self.restore();return
  current=rows(self.run,'sink-inputs');chosen={key(x):x for x in select_program(current,physical_index,self.classify)}
  all_current={key(x):x for x in current}
  for k in list(self.entries):
   if k not in chosen:
    row=all_current.get(k);e=self.entries[k]
    if row and raw(row) in (e['applied'],e.get('previousApplied')) and self.classify(row.get('properties',{})):self.set_volume(row,e['baseline'])
    self.entries.pop(k);self.persist()
  for k,row in chosen.items():
   current_raw=raw(row);e=self.entries.get(k)
   if not e:e={'baseline':current_raw,'applied':current_raw};self.entries[k]=e;self.persist()
   elif current_raw!=e['applied']:
    # Native player/user changed its own volume; adopt that exact new baseline instead of restoring stale gain.
    e.update(baseline=current_raw,applied=current_raw);self.persist()
   desired=volume_at(e['baseline'],self.gain)
   if desired!=current_raw:
    # Persist before changing gain, including both possible states for crash recovery.
    e['previousApplied']=e['applied'];e['applied']=desired;self.persist()
    try:self.set_volume(row,desired)
    except (OSError,subprocess.SubprocessError):e['applied']=e['previousApplied'];self.persist();raise
   
def physical_route(run=call):
 state=read(ROUTE,{}) or {};physical=state.get('physical')
 if state.get('program_route')!='direct' or not physical or run('get-default-sink')!=physical:return None
 found=[x for x in rows(run,'sinks') if x.get('name')==physical];return found[0]['index'] if len(found)==1 else None

def main():
 global STOP
 parser=argparse.ArgumentParser();parser.add_argument('--restore',action='store_true');args=parser.parse_args();d=NativeDuck()
 if args.restore:return
 def stop(*_):
  global STOP;STOP=True
 signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
 try:
  idx=None;last_route_check=0
  while not STOP:
   now=time.monotonic_ns();active=lease_active(read(LEASE,{}),now) or lease_active(read(INTERCOM_LEASE,{}),now)
   # Normal idle only checks a tiny lease file; no PipeWire subprocess churn.
   if not active and d.gain==1 and not d.entries:
    idx=None;last_route_check=0;time.sleep(.05);continue
   if now-last_route_check>100_000_000 or idx is None:
    idx=physical_route();last_route_check=now
   d.tick(idx is not None and active,idx);time.sleep(.025)
 finally:d.restore()
if __name__=='__main__':main()

