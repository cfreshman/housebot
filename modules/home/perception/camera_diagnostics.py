"""Nonintrusive camera incident diagnostics (numeric metadata only).
No image/audio reads, no pairing, no camera setting changes.
"""
from __future__ import annotations
import datetime as dt,json,math,os,re,socket,subprocess,threading,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
BASE=Path(__file__).resolve().parents[3];ROOT=BASE/'state'
from direct_gopro import DirectGoPro
STATUS_IDS={1:'batteryPresent',2:'batteryBars',6:'overheating',8:'busy',10:'encoding',13:'encodingSeconds',17:'wirelessEnabled',19:'pairingState',22:'wifiScanState',23:'wifiScanSuccess',24:'wifiProvisioningState',31:'connectedDevices',32:'previewStream',55:'previewAvailable',56:'wifiBars',69:'apMode',70:'batteryPercent',76:'wirelessBand',82:'ready',85:'cold',115:'usbConnected',116:'usbControlled'}
def ts():return dt.datetime.now(dt.timezone.utc).isoformat()
def selected_status(data):
 s=data.get('status',{}) if isinstance(data,dict) else {};out={}
 for k,name in STATUS_IDS.items():
  v=s.get(str(k))
  if isinstance(v,(int,float,bool)) and math.isfinite(v):out[name]=v
 out['chargingIndicator']=True if out.get('batteryBars')==4 else None
 # USB Connected is not universal evidence of charging/external power.
 out['externalPower']='charging-indicated' if out['chargingIndicator'] else 'unknown'
 return out
def error(e):
 reason=getattr(e,'reason',None)
 return {'error':type(e).__name__,'reasonType':type(reason).__name__ if reason is not None else None,'winerror':getattr(e,'winerror',None) or getattr(reason,'winerror',None),'verifyCode':getattr(reason,'verify_code',None),'httpStatus':getattr(e,'code',None)}
def tcp(host,port=443,timeout=1.5):
 t=time.monotonic()
 try:
  with socket.create_connection((host,port),timeout):pass
  return {'reachable':True,'elapsedMs':round((time.monotonic()-t)*1000,1)}
 except OSError as e:return {'reachable':False,'elapsedMs':round((time.monotonic()-t)*1000,1),**error(e)}
def route_snapshot(camera_ip):
 # Only default route, NIC link status, and camera/gateway ARP states.
 ps=r"""
$ErrorActionPreference='Stop'
$r=Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0'|Sort-Object RouteMetric|Select-Object -First 1
if(!$r){'{}';exit}
$n=Get-NetAdapter -Name $r.InterfaceAlias -ErrorAction SilentlyContinue
$g=Get-NetNeighbor -IPAddress $r.NextHop -ErrorAction SilentlyContinue|Select-Object -First 1
$c=Get-NetNeighbor -IPAddress $camera -ErrorAction SilentlyContinue|Select-Object -First 1
[pscustomobject]@{gateway=$r.NextHop;interface=$r.InterfaceAlias;linkStatus=[string]$n.Status;gatewayNeighbor=[string]$g.State;cameraNeighbor=[string]$c.State}|ConvertTo-Json -Compress
"""
 try:
  import ipaddress
  ip=str(ipaddress.ip_address(camera_ip));assert ipaddress.ip_address(ip).is_private
  cp=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',"$camera='"+ip+"'\n"+ps],capture_output=True,text=True,timeout=4,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  return json.loads(cp.stdout) if cp.returncode==0 else {'error':'route-query-failed'}
 except Exception as e:return error(e)
def ping(host):
 if not host:return None
 try:
  import ipaddress
  h=str(ipaddress.ip_address(host));assert ipaddress.ip_address(h).is_private
  t=time.monotonic();cp=subprocess.run(['ping.exe','-n','1','-w','900',h],capture_output=True,timeout=3,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  return {'reachable':cp.returncode==0,'elapsedMs':round((time.monotonic()-t)*1000,1)}
 except Exception as e:return error(e)
def rain_probe(camera_ip):
 # Independent pre-existing SSH host, no camera credentials or HTTP request.
 # TCP connect-only probes differentiate local camera/path failure from WAN.
 import ipaddress,shlex
 ip=str(ipaddress.ip_address(camera_ip));assert ipaddress.ip_address(ip).is_private
 remote="""import sys,socket,time,json,subprocess
ip=sys.argv[1]
def probe(addr):
 t=time.monotonic()
 try:
  with socket.create_connection((addr,443),1.5):pass
  return {'reachable':True,'elapsedMs':round((time.monotonic()-t)*1000,1)}
 except OSError as e:return {'reachable':False,'error':type(e).__name__,'elapsedMs':round((time.monotonic()-t)*1000,1)}
try:
 line=subprocess.check_output(['ip','route','show','default'],text=True,timeout=2).splitlines()[0].split();gateway=line[line.index('via')+1]
except Exception:gateway=None
try:gw=subprocess.run(['ping','-c','1','-W','1',gateway],capture_output=True,timeout=2).returncode==0 if gateway else None
except Exception:gw=None
print(json.dumps({'gatewayReachable':gw,'cameraTcp443':probe(ip),'wanTcp443':probe('1.1.1.1')}))
"""
 t=time.monotonic()
 try:
  cp=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=3','-o','ServerAliveInterval=1','-o','ServerAliveCountMax=1','rain.local','python3 -c '+shlex.quote(remote)+' '+shlex.quote(ip)],capture_output=True,text=True,timeout=9,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  return {'sshReachable':cp.returncode==0,'elapsedMs':round((time.monotonic()-t)*1000,1),**(json.loads(cp.stdout) if cp.returncode==0 else {})}
 except Exception as e:return {'sshReachable':False,**error(e)}
def signal_summary(root,source,now_ns):
 # Metadata only. Never use the timestamp of the last clock *file write* as a packet time.
 def load(path):
  try:return json.loads(path.read_text(encoding='utf-8-sig'))
  except (ValueError,OSError):return {}
 c=load(root/f'camera-clock-{source}.json');f=load(root/'segmentation-input'/f'{source}.json')
 if c.get('source')!=source or f.get('source')!=source:return {}
 cc=f.get('captureClock') or {}
 witnesses=c.get('videoPTS') or []
 last=witnesses[-1] if witnesses else {}
 raw=last.get('arrivalUtcNs')
 return dict(sampledUtcNs=now_ns,decodedAt=f.get('observedAt'),decodedMonoNs=cc.get('decodedArrivalMonotonicNs'),
             sourcePts=cc.get('sourcePts'),timebase=[cc.get('sourceTimebaseNumerator'),cc.get('sourceTimebaseDenominator')],
             decoder=cc.get('decoderEpoch'),decodedTransport=cc.get('transportEpoch'),wireTransport=c.get('sourceEpoch'),
             packetUtcNs=raw,packetMonoNs=last.get('arrivalMonoNs'),packetPts90k=last.get('pts90k'),
             packetAgeMs=round((now_ns-raw)/1e6,2) if type(raw) is int else None)
def raw_baseline(q,evidence,now):
 if not isinstance(q,dict) or q.get('rawCameraFresh') is not True:return False
 age=q.get('rawCameraAgeMs')
 if type(age) not in (int,float) or not 0<=age<2500:return False
 try:
  sampled=dt.datetime.fromisoformat(evidence['decodedAt'].replace('Z','+00:00'))
  return sampled.tzinfo is not None and -.5<=now-sampled.timestamp()<2.5
 except (KeyError,ValueError,TypeError,AttributeError):return False
class EvidenceLog:
 def __init__(self,source):self.source=source;self.path=ROOT/('camera-recovery-'+source+'-debug.jsonl');self.lock=threading.Lock()
 def write(self,kind,**fields):
  d={'at':ts(),'source':self.source,'kind':kind,**fields}
  with self.lock:
   for _ in range(10):
    try:
     if self.path.exists() and self.path.stat().st_size>1024*1024:os.replace(self.path,self.path.with_suffix('.previous.jsonl'))
     with self.path.open('a',encoding='utf-8') as f:f.write(json.dumps(d,separators=(',',':'))+'\n')
     return
    except PermissionError:time.sleep(.05)
   print('camera diagnostics log temporarily blocked',self.source,flush=True)
class Diagnostics:
 def __init__(self,profile):
  self.camera_path_sample=None
  self.p=profile;self.log=EvidenceLog(profile['source']);self.cfg=ROOT/profile['config'];self.camera_lock=threading.Lock();self.last_network=-1e9;self.last_camera=-1e9;self.last_rain=-1e9;self.inflight=None;self.last_state=None;self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='camera-diagnostics')
 def camera(self,c,reason):
  with self.camera_lock:
   t=time.monotonic()
   try:
    r=c.get('/gopro/camera/state');self.log.write('camera-state',reason=reason,elapsedMs=round((time.monotonic()-t)*1000,1),**selected_status(r))
   except Exception as e:self.log.write('camera-state-error',reason=reason,elapsedMs=round((time.monotonic()-t)*1000,1),**error(e))
 def sample(self,state,age,do_camera,do_rain):
  t=time.monotonic()
  try:
   try:self.log.write('transport',state=state,**signal_summary(ROOT,self.p['source'],time.time_ns()))
   except Exception as e:self.log.write('transport-observation-error',**error(e))
   c=DirectGoPro(self.cfg);route=route_snapshot(c.ip)
   # Local gateway and external egress are separate; WAN TCP does not send application data.
   observation=dict(state=state,feedAgeMs=age,route=route,gatewayIcmp=ping(route.get('gateway')),wanTcp443=tcp('1.1.1.1'),cameraTcp443=tcp(c.ip) if state!='healthy' else None,elapsedMs=round((time.monotonic()-t)*1000,1))
   self.log.write('network',**observation)
   # Publish only the completed diagnostic, never an address or a new probe.
   camera_path=observation['cameraTcp443']
   self.camera_path_sample=(time.monotonic(),state,camera_path['reachable'] if camera_path and 'reachable' in camera_path else None)
   if do_rain:self.log.write('independent-rain',state=state,**rain_probe(c.ip))
   if do_camera and state=='healthy':
    h=json.loads((ROOT/'perception-health.json').read_text(encoding='utf-8-sig'));q=h.get('sources',{}).get(self.p['source'],{})
    if not (ROOT/('camera-recovery-'+self.p['source']+'-maintenance.json')).exists() and raw_baseline(q,signal_summary(ROOT,self.p['source'],time.time_ns()),time.time()):self.camera(c,'healthy-baseline')
  except Exception as e:self.log.write('diagnostic-error',**error(e))
 def tick(self,state,age):
  now=time.monotonic();transition=state!=self.last_state;self.last_state=state
  if self.inflight and not self.inflight.done():return
  due=transition or now-self.last_network>=15
  camera=state=='healthy' and now-self.last_camera>=45
  rain=bool(self.p.get('rainDiagnostics')) and ((self.last_rain==-1e9) or (state!='healthy' and now-self.last_rain>=30))
  if not (due or camera or rain):return
  self.last_network=now
  if camera:self.last_camera=now
  if rain:self.last_rain=now
  self.inflight=self.pool.submit(self.sample,state,age,camera,rain)
 def stop(self):self.pool.shutdown(wait=False,cancel_futures=True)



