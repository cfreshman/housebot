import {createPairedDisplayLauncher} from './paired-display-launcher.mjs';import {createPairedDisplayIpcClient} from './paired-display-delegation.mjs';
import {createNativeClockSource} from './native-clock-source.candidate.mjs';
import {createRegisteredVideoSource} from './registered-video-source.candidate.mjs';
import {createRegisteredSourceCapabilities} from './registered-source-capabilities.candidate.mjs';
import {createNativePublisherLauncher} from './native-publisher-launch.candidate.mjs';
import {createOwnerPublisherSupervisor} from './owner-publisher-supervisor.candidate.mjs';
import {createOwnerGuestLiveKitReader} from './owner-guest-livekit-reader.candidate.mjs';
import {createOwnerVideoJournal} from './owner-video-journal.candidate.mjs';
import {execFile} from 'node:child_process';import {promisify} from 'node:util';
import {readFile,stat} from 'node:fs/promises';import {join,isAbsolute} from 'node:path';
const run=promisify(execFile),validId=x=>typeof x==='string'&&/^[a-z0-9][a-z0-9-]{0,79}$/.test(x);
async function json(path){try{const s=await stat(path);if(!s.isFile()||s.size>1_000_000)return null;return JSON.parse(await readFile(path,'utf8'))}catch{return null}}
export function createOwnerLiveKitRuntime({config,nativeRoutes,ownerRequest,fetchImpl=fetch,onDiagnostic=()=>{},pairedDisplay=null}){
 if(!config||config.enabled!==true||!['executable','ffprobe','clockStateDirectory','journalPath'].every(k=>typeof config[k]==='string'&&isAbsolute(config[k])))throw Error('explicit owner deployment required');
 const selected=new Map();const displayBridge=config.pairedBrowserEnabled===true&&pairedDisplay?createPairedDisplayIpcClient(pairedDisplay):null;const isPaired=(op,id)=>!!displayBridge&&op==='camera.live.read'&&/^browser-[a-f0-9]{24}$/.test(id);
 for(const c of config.sources??(Array.isArray(config.enabledSourceIds)?config.enabledSourceIds.map(sourceId=>({sourceId,kind:'native-clock',op:'camera.live.read'})):[])){
  if(!validId(c?.sourceId)||selected.has(c.sourceId)||!['native-clock','enrolled-camera','display'].includes(c.kind)||c.op!==(c.kind==='display'?'kiosk.live.read':'camera.live.read')||c.kind==='native-clock'&&!Object.hasOwn(nativeRoutes,c.sourceId)||c.kind==='display'&&!isAbsolute(c.registryFile??''))throw Error('invalid selected source descriptor');
  if(c.expected!==undefined&&(!['h264','vp8'].includes(c.expected?.codec)||![c.expected?.width,c.expected?.height].every(n=>Number.isSafeInteger(n)&&n>0&&n<=4096)))throw Error('invalid expected encoded descriptor');
  selected.set(c.sourceId,c);
 }
 if(!selected.size)throw Error('explicit staged source selection required');
 const {origin,clockStateDirectory:state}=config;
 const native=createNativeClockSource({routes:Object.fromEntries([...selected.values()].filter(c=>c.kind==='native-clock').map(c=>[c.sourceId,nativeRoutes[c.sourceId]])),readClock:async id=>json(join(state,'camera-clock-'+id+'.json')),probe:async ({rtspPort,path})=>{
  const {stdout}=await run(config.ffprobe,['-v','error','-rtsp_transport','tcp','-rw_timeout','3000000','-analyzeduration','1000000','-probesize','256000','-allowed_media_types','video','-select_streams','v:0','-show_entries','stream=codec_name,width,height','-of','json','rtsp://127.0.0.1:'+rtspPort+'/'+path],{timeout:4000,maxBuffer:8192,windowsHide:true});
  const x=JSON.parse(stdout).streams;if(!Array.isArray(x)||x.length!==1)return null;return {codec:x[0].codec_name,width:x[0].width,height:x[0].height};
 }});
 const readTransport=()=>json(join(state,'browser-video-transport.json'));
 const cap=createRegisteredSourceCapabilities({nativeLookup:id=>selected.get(id)?.kind==='native-clock'?native(id):null,
  readExternal:id=>selected.get(id)?.kind==='enrolled-camera'?json(join(state,'local-camera-sensors',id+'.json')):null,
  readDisplay:id=>selected.get(id)?.kind==='display'?json(selected.get(id).registryFile):null,
  readTransport,
  readPath:async ({port,path})=>{const c=await readTransport();if(c?.enabled!==true||port!==c.apiPort||!Number.isSafeInteger(port)||port<1024||port>65535||!/^browser-session-[0-9a-f]{32}$/.test(path))return null;const r=await fetchImpl('http://127.0.0.1:'+port+'/v3/paths/get/'+path,{redirect:'error',cache:'no-store',signal:AbortSignal.timeout(700)});return r.ok?await r.json():null}});
 const baseResolve=createRegisteredVideoSource({lookup:cap.lookup});
 const resolveSource=async q=>{if(isPaired(q.op,q.sourceId)){try{const b=await displayBridge.probe(q.sourceId);if(b?.sourceId===q.sourceId&&b.op===q.op&&b.layer===q.layer&&b.transport==='paired-browser-direct')return b}catch{};return null}const c=selected.get(q.sourceId);if(c?.op!==q.op)return null;const b=await baseResolve(q);return b&&(!c.expected||['codec','width','height'].every(k=>b[k]===c.expected[k]))?b:null};
 const supervisor=createOwnerPublisherSupervisor({resolveSource,origin,onDiagnostic,requestOwnerLease:({ownerId,...input})=>ownerRequest('owner-read-video-lease',input),pairedDisplayLaunch:displayBridge?createPairedDisplayLauncher({bridge:displayBridge}).launch:null,launch:createNativePublisherLauncher({executable:config.executable,dllDirs:config.dllDirs,origin})});
 const reader=createOwnerGuestLiveKitReader({resolveSource,supervisor,ownerRequest,origin,journal:createOwnerVideoJournal(config.journalPath)});
 return {...reader,async support(j){if(j?.action!=='livekit-support'||!['camera.live.read','kiosk.live.read'].includes(j.op)||!j.owner||!j.grantId)throw Error('exact claimed support job required');if(isPaired(j.op,j.resource)){const ready=!!await resolveSource({op:j.op,sourceId:j.resource,layer:'full'});return{type:'guest-livekit-video-support',resource:j.resource,op:j.op,available:ready,layers:ready?['full']:[]}}const available=selected.get(j.resource)?.op===j.op;if(available&&!await resolveSource({op:j.op,sourceId:j.resource,layer:'full'}))throw Error('registered source temporarily unavailable');return {type:'guest-livekit-video-support',resource:j.resource,op:j.op,available,layers:available?['full']:[]}}};
}

