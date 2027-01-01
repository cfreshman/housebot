// Normalize trusted source registry receipts into the existing layer contract.
// This module reads no media and never chooses a route from a Guest request.
const idOk=x=>typeof x==='string'&&/^[a-z0-9][a-z0-9-]{0,79}$/.test(x);
const validDims=x=>Number.isSafeInteger(x?.width)&&x.width>0&&x.width<=4096&&Number.isSafeInteger(x?.height)&&x.height>0&&x.height<=4096;
const epochOk=x=>typeof x==='string'&&x.length>0&&x.length<=200;
const dateMs=x=>typeof x==='string'?Date.parse(x):Number.isFinite(x)?x:NaN;
const fresh=(x,now,max=5000)=>Number.isFinite(dateMs(x))&&now-dateMs(x)>=-500&&now-dateMs(x)<=max;
const portOk=x=>Number.isSafeInteger(x)&&x>=1024&&x<=65535;
const sessionPath=x=>typeof x==='string'&&/^browser-session-[0-9a-f]{32}$/.test(x);
const supported=new Set(['h264','vp8']);
const trackCodec=x=>typeof x==='string'?x.toLowerCase():null;
function actualVideoOnly(info){if(info?.ready!==true||!Array.isArray(info.tracks)||info.tracks.length!==1)return null;return trackCodec(info.tracks[0])}
function layer({codec,width,height,epoch,at,port,path}){return {ready:true,codec,width,height,sourceEpoch:epoch,observedAt:dateMs(at),rtspPort:port,path}}
function descriptor(id,op,full){return {sourceId:id,readCapability:op,ready:true,audio:false,layers:{full}}}
// readExternal reads the existing owner-local enrolled camera record, not
// a remote descriptor. readPath is the trusted local MediaMTX API metadata.
export function createRegisteredSourceCapabilities({nativeLookup,readExternal,readDisplay,readTransport,readPath,clock=Date.now}){
 if(![nativeLookup,readExternal,readDisplay,readTransport,readPath].every(f=>typeof f==='function'))throw Error('existing source registry readers required');
 async function external(id){
  const r=await readExternal(id),now=clock();
  if(r?.schema!==1||r.id!==id||r.kind!=='camera'||!['enrolled-native-mtls','paired-browser-webrtc','paired-browser-e2e','paired-browser-dual'].includes(r.transport))return {kind:'unregistered'};
  const paired=r.transport.startsWith('paired-browser-'),v=r.encodedVideo;
  if(!v?.ready||!fresh(v.observedAt,now)||!validDims(v)||!epochOk(v.epoch)||!idOk(v.path)||!portOk(v.rtspPort)){
   return {kind:'camera',mechanism:paired&&fresh(r.lastReceivedAt,now)?'paired-browser-direct-candidate':'offline',available:false,reason:paired&&fresh(r.lastReceivedAt,now)?'sampled-camera-live-encoded-unavailable':'encoded-unavailable'};
  }
  if(paired){
   const cfg=await readTransport();
   if(cfg?.enabled!==true||v.rtspPort!==cfg.rtspPort||v.whepPort!==cfg.whipPort||!portOk(cfg.apiPort)||!sessionPath(v.path))return {kind:'camera',available:false,reason:'registered-transport-mismatch'};
   const actual=actualVideoOnly(await readPath({port:cfg.apiPort,path:v.path}));
   if(actual!==v.protocol)return {kind:'camera',available:false,reason:'actual-video-track-mismatch'};
  }else if(v.protocol!=='h264'||!fresh(r.lastReceivedAt,now))return {kind:'camera',available:false,reason:'native-encoded-unavailable'};
  if(!supported.has(v.protocol))return {kind:'camera',available:false,mechanism:paired?'paired-browser-direct-candidate':'none',reason:'native-preencoded-codec-unsupported'};
  return {kind:'camera',available:true,mechanism:'native-preencoded',descriptor:descriptor(id,'camera.live.read',layer({codec:v.protocol,width:v.width,height:v.height,epoch:v.epoch,at:v.observedAt,port:v.rtspPort,path:v.path}))};
 }
 async function display(id){
  const r=await readDisplay(id),now=clock();
  if(!r||r.sourceId!==id||r.kind!=='display-surface'||r.captureKind!=='dedicated-tab-video')return {kind:'unregistered'};
  if(r.ready!==true||r.audio!==false||!fresh(r.receivedAt,now)||!validDims(r)||!epochOk(r.session)||!sessionPath(r.path)||!Number.isSafeInteger(r.framesEncoded)||r.framesEncoded<=0)return {kind:'display',available:false,reason:'registered-display-unavailable'};
  const cfg=await readTransport();if(cfg?.enabled!==true||!portOk(cfg.rtspPort)||!portOk(cfg.apiPort))return {kind:'display',available:false,reason:'registered-transport-unavailable'};
  const codec=actualVideoOnly(await readPath({port:cfg.apiPort,path:r.path}));
  if(!supported.has(codec))return {kind:'display',available:false,reason:'actual-video-track-unavailable'};
  return {kind:'display',available:true,mechanism:'native-preencoded',descriptor:descriptor(id,'kiosk.live.read',layer({codec,width:r.width,height:r.height,epoch:r.session,at:r.receivedAt,port:cfg.rtspPort,path:r.path}))};
 }
 async function capability(id){
  if(!idOk(id))return {kind:'unregistered',available:false};
  const native=await nativeLookup(id);
  if(native)return {kind:'camera',available:true,mechanism:'native-preencoded',descriptor:native};
  const e=await external(id);if(e.kind!=='unregistered')return e;
  return display(id);
 }
 return {capability,lookup:async id=>(await capability(id)).descriptor??null};
}
