"""Source-local camera recovery supervisor; no camera media or speech consumed.
A source adapter handles recovery control independently from the perception pipeline.
"""
from __future__ import annotations
import argparse,datetime as dt,ipaddress,json,math,os,re,subprocess,sys,time,uuid
from pathlib import Path
BASE=Path(__file__).resolve().parents[3];ROOT=BASE/'state';sys.path.insert(0,str(BASE/'src'/'housebot'/'runtime'))
from perception_scheduler import exclusive_resource
from direct_gopro import DirectGoPro
from camera_diagnostics import Diagnostics,error as diagnostic_error
from camera_incidents import Incidents
from camera_return_signal import CameraReturnSignal
from sample_freshness import freshness
def now_iso():return dt.datetime.now(dt.timezone.utc).isoformat()
def stamp(v):
 try:return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
 except (ValueError,TypeError,AttributeError):return None
def read(p):
 try:return json.loads(p.read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return {}
def atomic(p,doc):
 q=p.with_suffix('.'+str(os.getpid())+'.'+uuid.uuid4().hex+'.tmp');q.write_text(json.dumps(doc,separators=(',',':')),encoding='utf-8')
 for _ in range(40):
  try:os.replace(q,p);return
  except PermissionError:time.sleep(.05)
 try:q.unlink(missing_ok=True)
 except OSError:pass
 raise PermissionError('atomic status replacement remained blocked')
def frame_age(health,source,clock=None):
 clock=time.time() if clock is None else clock
 q=read(ROOT/'segmentation-input'/f'{source}.json');t=stamp(q.get('observedAt'))
 if q.get('source')!=source or t is None or not re.fullmatch('[a-f0-9]{64}',str(q.get('sha256',''))) or clock-t<-.5:return None
 age=max(0,(clock-t)*1000)
 return freshness(age,q,read(ROOT/f'camera-clock-{source}.json'),2500)
def packet_fresh(source):
 q=read(ROOT/f'camera-clock-{source}.json');v=q.get('videoPTS') or []
 try:return q.get('source')==source and -.5<=(time.time_ns()-q['atUtcNs'])/1e9<=3 and -.5<=(time.time_ns()-v[-1]['arrivalUtcNs'])/1e9<=3
 except (KeyError,TypeError,IndexError):return False
class RecoveryPolicy:
 def __init__(self):self.next=0.;self.last_ble=-1e9;self.last_start=-1e9;self.last_decoder=-1e9;self.failures=0;self.last_success=None
 def admit(self,age,now):
  if age is None:return 'unknown'
  if age<2500:
   if self.failures or self.last_start!=-1e9:self.last_success=now
   self.failures=0;self.next=0;self.last_start=-1e9;self.last_decoder=-1e9
   return 'healthy'
  if age<15000:return 'waiting'
  return 'attempt' if now>=self.next else 'backoff'
 def attempt(self,now,success=False):
  self.failures+=1
  self.next=now+(15 if success else min(120,10*2**min(self.failures-1,4)))
 def should_ble(self,now):return now-self.last_ble>=300
 def should_decoder(self,now):return now-self.last_start>=12 and now-self.last_decoder>=120 and self.last_start!=-1e9
class Log:
 def __init__(self,source):
  self.source=source;self.path=ROOT/('camera-recovery-'+source+'.jsonl')
 def event(self,stage,**fields):
  row={'at':now_iso(),'source':self.source,'stage':stage,**fields}
  for _ in range(10):
   try:
    if self.path.exists() and self.path.stat().st_size>512*1024:
     p=self.path.with_suffix('.previous.jsonl');os.replace(self.path,p)
    with self.path.open('a',encoding='utf-8') as f:f.write(json.dumps(row,separators=(',',':'))+'\n')
    return
   except PermissionError:time.sleep(.05)
  print('recovery log temporarily blocked',self.source,stage,flush=True)
class GoProAdapter:
 def __init__(self,profile,log):
  self.p=profile;self.log=log;self.source=profile['source'];self.port=int(profile['udpPort']);self.cfg=ROOT/profile['config'];self.diagnostics=None
  if not re.fullmatch(r'[a-zA-Z0-9_-]{1,40}',self.source) or not 1024<=self.port<=40000 or not self.cfg.resolve().is_relative_to(ROOT.resolve()):raise ValueError('profile')
 def status(self):
  c=DirectGoPro(self.cfg)
  if self.diagnostics:
   with self.diagnostics.camera_lock:d=c.get('/gopro/webcam/status')
  else:d=c.get('/gopro/webcam/status')
  self.log.event('lan-status',status=d.get('status'),error=d.get('error'))
  if self.diagnostics:self.diagnostics.camera(c,'recovery-before-control')
  return c
 def start(self,c):
  if self.diagnostics:
   with self.diagnostics.camera_lock:c.start(self.port)
  else:c.start(self.port)
  self.log.event('existing-stream-start-accepted',udpPort=self.port)
 def reconnect_ble(self):
  args=[self.p['blePython'],'-u',str(Path(__file__).with_name('cohn_reconnect_ble.py')),'--serial',self.p['bleSerialSuffix'],'--ssid',self.p['rememberedSSID']]
  cp=subprocess.run(args,capture_output=True,text=True,timeout=100,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  ip=None
  for line in cp.stdout.splitlines()[-64:]:
   try:r=json.loads(line)
   except ValueError:continue
   stage=r.get('stage')
   if not isinstance(stage,str):continue
   # Allowlisted schema only; never log raw SDK bytes, credentials or exception text.
   detail={k:r[k] for k in ('serialSuffix','services','action','provisioned','state','enabled','address','error','winerror','eventAt','elapsedMs','rssi','service','durationMs','errorCode','status') if k in r}
   self.log.event('ble-'+stage,**detail)
   if stage=='lan-candidate':ip=r.get('ip')
  if cp.returncode!=0 or not ip:return False,False
  if not ipaddress.ip_address(ip).is_private:return False,False
  cfg=read(self.cfg);old=cfg['ip'];c=DirectGoPro(self.cfg);c.ip=ip
  info=c.get('/gopro/camera/info')
  # Existing CA and stored credentials must authenticate the actual same camera before updating IP.
  serial=str(info.get('serial_number') or info.get('serialNumber') or '')
  if serial and not serial.endswith(self.p['bleSerialSuffix']):raise ValueError('camera identity mismatch')
  if ip!=old:
   cfg['ip']=ip;atomic(self.cfg,cfg);self.log.event('authenticated-address-changed')
  return True,ip!=old
 def local_decoder_retry(self):
  # Exact structural process match: only a decoder child of this source's existing
  # capture worker; excludes shared MediaMTX, other source, and clean relay.
  ps=r"""
$ErrorActionPreference='Stop'
$source=$args[0];$port=[int]$args[1]+10000
$needle='udp://127.0.0.1:'+$port+'?'
$matches=@(Get-CimInstance Win32_Process -Filter "Name='ffmpeg.exe'" | Where-Object {
 $_.CommandLine.Contains($needle) -and $_.CommandLine.Contains('rawvideo -f nut pipe:1')
})
$valid=@()
foreach($q in $matches){
 $parent=Get-CimInstance Win32_Process -Filter "ProcessId=$($q.ParentProcessId)" -ErrorAction SilentlyContinue
 if($parent -and $parent.Name -eq 'python.exe' -and $parent.CommandLine.Contains('raw-snapshot-broker.py') -and $parent.CommandLine.TrimEnd().EndsWith(' '+$source)){
   $valid+=,$q
 }
}
if($valid.Count -ne 1){Write-Output ('match-count='+$valid.Count);exit 2}
$q=$valid[0];$check=Get-CimInstance Win32_Process -Filter "ProcessId=$($q.ProcessId)" -ErrorAction SilentlyContinue
if(-not $check -or $check.CreationDate -ne $q.CreationDate -or $check.CommandLine -ne $q.CommandLine){exit 3}
Stop-Process -Id $q.ProcessId -ErrorAction Stop
Write-Output ('recycled-pid='+$q.ProcessId)
"""
  # Pass trusted profile values as explicitly quoted literals, no user-provided shell code.
  if not re.fullmatch(r'[a-zA-Z0-9_-]+',self.source):raise ValueError('source')
  prefix="$source='"+self.source+"';$basePort="+str(self.port)+"\n"
  ps=ps.replace("$source=$args[0];$port=[int]$args[1]+10000","$port=$basePort+10000")
  cp=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',prefix+ps],capture_output=True,text=True,timeout=12,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  # Process ID and exact match count only; never log command lines.
  m=re.search(r'recycled-pid=(\d+)',cp.stdout)
  self.log.event('decoder-retry',accepted=bool(cp.returncode==0 and m),pid=int(m.group(1)) if m else None)
  return bool(cp.returncode==0 and m)
def main():
 p=argparse.ArgumentParser();p.add_argument('--profile',type=Path,required=True);a=p.parse_args();profile=read(a.profile)
 source=profile.get('source')
 if not isinstance(source,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,40}',source):raise ValueError('source')
 if profile.get('adapter')!='gopro-cohn':raise ValueError('adapter not registered')
 log=Log(source);adapter=GoProAdapter(profile,log);policy=RecoveryPolicy();diagnostics=Diagnostics(profile) if profile.get('diagnostics') else None;adapter.diagnostics=diagnostics
 maintenance=ROOT/('camera-recovery-'+source+'-maintenance.json')
 status_path=ROOT/('camera-recovery-'+source+'.json');pidfile=ROOT/('camera-recovery-'+source+'.pid')
 incidents=Incidents()
 returned=CameraReturnSignal()
 def report(state,age,**fields):
  try:atomic(status_path,{'source':source,'pid':os.getpid(),'updatedAt':now_iso(),'state':state,'feedAgeMs':age,'attemptsSinceFresh':policy.failures,'nextAttemptSeconds':max(0,round(policy.next-time.monotonic(),1)),'incident':incidents.summary(time.time()),**fields})
  except OSError as e:log.event('status-write-deferred',error=type(e).__name__)
 def exc(stage,e):log.event(stage,**diagnostic_error(e))
 with exclusive_resource(ROOT/'runtime-leases'/('camera-recovery-'+source+'.lock')) as held:
  if not held:raise SystemExit('existing source recovery lease')
  pidfile.write_text(str(os.getpid()));log.event('started',adapter=profile['adapter'])
  last_state=None
  try:
   while True:
    now=time.monotonic();age=frame_age(read(ROOT/'perception-health.json'),source);m=read(maintenance);ep=read(ROOT/('camera-lens-epoch-'+source+'.json'));planned=m.get('state') if maintenance.exists() else ('lens-transition' if ep.get('phase')=='transitioning' else None)
    for kind,fields in incidents.update(time.time(),age,planned,ep.get('epoch')):log.event(kind,**fields)
    if maintenance.exists():returned.clear(now);report('paused-user-firmware-maintenance',age);time.sleep(3);continue
    state=policy.admit(age,now)
    if diagnostics:
     if returned.advance(now,state,getattr(diagnostics,'camera_path_sample',None)):
      log.event('earlier-path-recheck',feedAgeMs=age,priorWaitSeconds=round(max(0.,policy.next-now),2))
      state='attempt'
     diagnostics.tick(state,age)
    if state!='attempt':
     if last_state!=state:log.event('health-'+state,feedAgeMs=age);last_state=state
     report(state,age);time.sleep(3);continue
    last_state='attempt';log.event('recovery-attempt',feedAgeMs=age);report('recovering',age)
    # Recheck fresh evidence before any mutation; a spontaneous return is enough.
    if (a:=frame_age(read(ROOT/'perception-health.json'),source)) is None or a<2500:time.sleep(3);continue
    accepted=False
    if packet_fresh(source):
     if now-policy.last_decoder>=30:
      policy.last_decoder=now
      try:accepted=adapter.local_decoder_retry()
      except Exception as e:exc('snapshot-decoder-recovery-error',e)
     policy.attempt(time.monotonic(),accepted);report('awaiting-new-frame' if accepted else 'backoff',age);time.sleep(3);continue
    try:
     c=adapter.status()
     if (a:=frame_age(read(ROOT/'perception-health.json'),source)) is None or a<2500:
      time.sleep(3);continue
     if policy.should_decoder(now):
      policy.last_decoder=now;accepted=adapter.local_decoder_retry()
     else:
      adapter.start(c);policy.last_start=now;accepted=True
    except Exception as e:
     exc('lan-recovery-error',e)
     if policy.should_ble(now):
      policy.last_ble=now
      try:
       # BLE acts only on explicitly configured source and remembered AP.
       ok,changed=adapter.reconnect_ble()
       if ok:
        if (a:=frame_age(read(ROOT/'perception-health.json'),source)) is None or a<2500:
         time.sleep(3);continue
        if changed:
         policy.last_decoder=now;accepted=adapter.local_decoder_retry()
        else:
         adapter.start(adapter.status());policy.last_start=now;accepted=True
      except Exception as e:exc('ble-recovery-error',e)
    policy.attempt(time.monotonic(),accepted)
    report('awaiting-new-frame' if accepted else 'backoff',age)
    time.sleep(3)
  finally:
   if diagnostics:diagnostics.stop()
   if pidfile.exists() and pidfile.read_text().strip()==str(os.getpid()):pidfile.unlink()
if __name__=='__main__':main()




