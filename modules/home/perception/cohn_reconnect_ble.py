"""Recover already-provisioned GoPro COHN through the exact saved BLE identity.
No pairing, certificate creation, new network provisioning, firmware or camera reset.
All status logging is structured and excludes credentials, raw GATT packets and SSIDs.
"""
import argparse,asyncio,datetime as dt,ipaddress,json,logging,re,sys,time
from pathlib import Path
from bleak import BleakScanner,BleakClient
from open_gopro.models import proto,constants
from open_gopro.models.constants.constants import FeatureId,ActionId,QueryCmdId,CmdId
from open_gopro.models.constants.uuids import GoProUUID
from open_gopro.parsers.response import BleRespBuilder
from open_gopro.network.ble.adapters.bleak_wrapper import uuid2bleak_string as u
from open_gopro.domain.communicator_interface import GoProBle
logging.disable(logging.CRITICAL)
START=time.monotonic()
STATUS_FIELDS={1:'batteryPresent',2:'batteryBars',6:'overheating',8:'busy',10:'encoding',17:'wirelessEnabled',22:'wifiScanState',23:'wifiScanSuccess',24:'wifiProvisioningState',31:'connectedDevices',32:'previewStream',56:'wifiBars',69:'apMode',70:'batteryPercent',76:'wirelessBand',82:'ready',85:'cold',115:'usbConnected',116:'usbControlled'}
ERROR_CODES={'exact-camera-not-advertising','not-provisioned','cohn-enable-rejected','network-scan-rejected','no-access-points','configured-home-network-unavailable','remembered-ap-reconnect-rejected','no-private-lan','ap-bounce-rejected','ap-mode-not-ready'}
def log(stage,**fields):print(json.dumps({'stage':stage,'eventAt':dt.datetime.now(dt.timezone.utc).isoformat(),'elapsedMs':round((time.monotonic()-START)*1000,1),**fields},separators=(',',':')),flush=True)
class Commands:
 def __init__(self,c):self.c=c;self.queue=asyncio.Queue();self.pending=[]
 async def notify(self,uuid):
  b=BleRespBuilder();b.set_uuid(uuid)
  def callback(_,data):
   nonlocal b
   try:
    b.accumulate(data)
    if b.is_finished_accumulating:
     self.queue.put_nowait(b.build());b=BleRespBuilder();b.set_uuid(uuid)
   except Exception as e:log('response-decode-error',error=type(e).__name__);b=BleRespBuilder();b.set_uuid(uuid)
  t=time.monotonic();await asyncio.wait_for(self.c.start_notify(u(uuid),callback),8);log('notify-subscribed',service=uuid.name,durationMs=round((time.monotonic()-t)*1000,1))
 async def send(self,uuid,feature,action,payload):
  data=bytes([feature.value,action.value])+payload.SerializeToString()
  for packet in GoProBle._fragment(data):
   await asyncio.wait_for(self.c.write_gatt_char(u(uuid),packet,response=True),7)
  log('command-sent',action=action.name)
 async def wait(self,cls,timeout=8,predicate=lambda x:True):
  for i,r in enumerate(self.pending):
   if isinstance(r.data,cls) and predicate(r.data):return self.pending.pop(i).data
  async with asyncio.timeout(timeout):
   while True:
    r=await self.queue.get()
    if isinstance(r.data,cls) and predicate(r.data):return r.data
    self.pending=(self.pending+[r])[-32:]
 async def classic(self,uuid,data):
  for packet in GoProBle._fragment(data):await asyncio.wait_for(self.c.write_gatt_char(u(uuid),packet,response=True),7)
 async def response(self,identifier,timeout=5):
  for i,r in enumerate(self.pending):
   if r.identifier==identifier:return self.pending.pop(i)
  async with asyncio.timeout(timeout):
   while True:
    r=await self.queue.get()
    if r.identifier==identifier:return r
    self.pending=(self.pending+[r])[-32:]
 async def diagnostic_status(self):
  await self.classic(GoProUUID.CQ_QUERY,bytes([QueryCmdId.GET_STATUS_VAL.value,*STATUS_FIELDS]))
  r=await self.response(QueryCmdId.GET_STATUS_VAL,5);d={}
  if isinstance(r.data,dict):
   for k,v in r.data.items():
    try:i=int(k.value if hasattr(k,'value') else k)
    except (TypeError,ValueError):continue
    if i in STATUS_FIELDS and isinstance(v,(int,float,bool)):d[STATUS_FIELDS[i]]=v
  log('camera-diagnostic-status',status=d);return d
 async def status(self):
  await self.send(GoProUUID.CQ_QUERY,FeatureId.QUERY,ActionId.REQUEST_GET_COHN_STATUS,proto.RequestGetCOHNStatus(register_cohn_status=False))
  s=await self.wait(proto.NotifyCOHNStatus)
  log('cohn-status',provisioned=bool(s.status==proto.EnumCOHNStatus.COHN_PROVISIONED),state=proto.EnumCOHNNetworkState.Name(s.state),enabled=bool(s.enabled),address=bool(s.ipaddress))
  return s
async def recover(serial,ssid,observe_only=False,ap_bounce=False):
 if not re.fullmatch(r'\d{4}',serial) or not 0<len(ssid)<=32:raise ValueError('profile')
 seen={}
 def match(d,a):
  ok=(a.local_name or d.name or '')=='GoPro '+serial
  if ok:seen['rssi']=a.rssi
  return ok
 log('scan-start',serialSuffix=serial)
 d=await BleakScanner.find_device_by_filter(match,timeout=12)
 if not d:raise RuntimeError('exact-camera-not-advertising')
 log('exact-camera-found',serialSuffix=serial,rssi=seen.get('rssi'))
 async with BleakClient(d,timeout=10) as c:
  log('ble-connected',services=len(list(c.services)))
  cmd=Commands(c);await cmd.notify(GoProUUID.CQ_QUERY_RESP)
  s=await cmd.status()
  try:await cmd.diagnostic_status()
  except Exception as e:log('camera-diagnostic-status-unavailable',error=type(e).__name__)
  if s.status!=proto.EnumCOHNStatus.COHN_PROVISIONED:raise RuntimeError('not-provisioned')
  if observe_only:
   if s.ipaddress and ipaddress.ip_address(s.ipaddress).is_private:log('lan-candidate',ip=s.ipaddress)
   return
  if not s.enabled:
   await cmd.notify(GoProUUID.CQ_COMMAND_RESP)
   await cmd.send(GoProUUID.CQ_COMMAND,FeatureId.COMMAND,ActionId.REQUEST_COHN_SETTING,proto.RequestSetCOHNSetting(cohn_active=constants.Toggle.ENABLE.value))
   result=await cmd.wait(proto.ResponseGeneric)
   if result.result!=proto.EnumResultGeneric.RESULT_SUCCESS:raise RuntimeError('cohn-enable-rejected')
   log('cohn-enable-accepted')
  # AP bounce deliberately opt-in and never requested by the watchdog: documented fallback only.
  if ap_bounce:
   if s.enabled:await cmd.notify(GoProUUID.CQ_COMMAND_RESP)
   await cmd.classic(GoProUUID.CQ_COMMAND,bytes([CmdId.SET_WIFI.value,1,2]))
   r=await cmd.response(CmdId.SET_WIFI,5)
   if not r.ok:raise RuntimeError('ap-bounce-rejected')
   log('ap-bounce-accepted')
   for _ in range(5):
    await asyncio.sleep(2);d=await cmd.diagnostic_status()
    if d.get('apMode')==1:break
   else:raise RuntimeError('ap-mode-not-ready')
  # Explicitly scan and reconnect only a previously configured exact AP.
  await cmd.notify(GoProUUID.CN_NET_MGMT_RESP)
  await cmd.send(GoProUUID.CM_NET_MGMT_COMM,FeatureId.NETWORK_MANAGEMENT,ActionId.SCAN_WIFI_NETWORKS,proto.RequestStartScan())
  initial=await cmd.wait(proto.ResponseStartScanning)
  if initial.result!=proto.EnumResultGeneric.RESULT_SUCCESS:raise RuntimeError('network-scan-rejected')
  done=await cmd.wait(proto.NotifStartScanning,timeout=18,predicate=lambda x:x.scanning_state==proto.EnumScanning.SCANNING_SUCCESS)
  if done.total_entries<=0:raise RuntimeError('no-access-points')
  await cmd.send(GoProUUID.CM_NET_MGMT_COMM,FeatureId.NETWORK_MANAGEMENT,ActionId.GET_AP_ENTRIES,proto.RequestGetApEntries(scan_id=done.scan_id,start_index=0,max_entries=min(100,done.total_entries)))
  found=await cmd.wait(proto.ResponseGetApEntries,timeout=10)
  if not any(e.ssid==ssid and e.scan_entry_flags & proto.EnumScanEntryFlags.SCAN_FLAG_CONFIGURED for e in found.entries):raise RuntimeError('configured-home-network-unavailable')
  log('remembered-ap-confirmed')
  await cmd.send(GoProUUID.CM_NET_MGMT_COMM,FeatureId.NETWORK_MANAGEMENT,ActionId.REQUEST_WIFI_CONNECT,proto.RequestConnect(ssid=ssid))
  r=await cmd.wait(proto.ResponseConnect)
  if r.result!=proto.EnumResultGeneric.RESULT_SUCCESS:raise RuntimeError('remembered-ap-reconnect-rejected')
  log('remembered-ap-reconnect-accepted')
  for _ in range(5):
   await asyncio.sleep(2);s=await cmd.status()
   if s.ipaddress and s.state==proto.EnumCOHNNetworkState.COHN_STATE_NetworkConnected and ipaddress.ip_address(s.ipaddress).is_private:
    log('lan-candidate',ip=s.ipaddress);return
  raise RuntimeError('no-private-lan')
def main():
 p=argparse.ArgumentParser();p.add_argument('--serial',required=True);p.add_argument('--ssid',required=True);p.add_argument('--observe-only',action='store_true');p.add_argument('--ap-bounce',action='store_true');a=p.parse_args()
 try:asyncio.run(recover(a.serial,a.ssid,a.observe_only,a.ap_bounce))
 except Exception as e:
  log('failed',error=type(e).__name__,errorCode=str(e) if str(e) in ERROR_CODES else None,winerror=getattr(e,'winerror',None));sys.exit(1)
if __name__=='__main__':main()

