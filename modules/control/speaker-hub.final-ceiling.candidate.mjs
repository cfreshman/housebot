import {parseConfig,verifyApplied,digest} from './output-ceiling-stage/output-ceiling.mjs';
import {readFile,writeFile,rename,unlink} from 'node:fs/promises';
import {X509Certificate,createHash} from 'node:crypto';
import {resolve,dirname} from 'node:path';
import {SpeakerGroupController} from './speaker-group-controller.mjs';
import {speakerClockShadowStatus} from './speaker-clock-envelope-shadow.mjs';
import {attachSpeakerTransport,groupTimingBudget} from './speaker-transport.final-ceiling.candidate.mjs';
import {createInterface} from 'node:readline';
import {performance} from 'node:perf_hooks';
import {watchSpeakerGroupCommands} from './speaker-group-command.mjs';
import {createPhysicalReferenceBridge} from './speaker-reference-bridge.priority.candidate.mjs';
import {createScheduledDiagnosticGate} from './scheduled-diagnostic-gate.candidate.mjs';
import {readDuckingLease} from '../messages/housebot-duck.mjs';
import {updateOutputGains} from './speaker-output-gain.mjs';
const arg=process.argv[2];if(!arg)throw Error('config path required');
const configPath=resolve(arg),base=dirname(configPath),cfg=JSON.parse(await readFile(configPath,'utf8'));
const file=p=>resolve(base,p);
const norm=s=>String(s).replace(/:/g,'').toUpperCase();
async function pinned(path,pin){const cert=await readFile(file(path));if(norm(new X509Certificate(cert).fingerprint256)!==norm(pin))throw Error('certificate enrollment mismatch');return cert;}
const cert=await pinned(cfg.serverCert,cfg.serverPin),key=await readFile(file(cfg.serverKey));
const ca=[];for(const d of cfg.devices)ca.push(await pinned(d.cert,d.fingerprint256));
if(process.argv.includes('--check')){console.log(JSON.stringify({checked:true,devices:cfg.devices.map(d=>({id:d.id,playback:d.playback,originCapture:d.originCapture})),bind:cfg.bind,port:cfg.port,allowActivation:cfg.allowActivation}));process.exit(0)}
const controller=new SpeakerGroupController({path:file(cfg.topology),registry:cfg.devices.map(({cert,fingerprint256,...d})=>d)});
await controller.start();
const calibration=new Map(Object.entries(cfg.calibration??{}));
let lastCalibrationText=null;const calibrationPath=file(cfg.calibrationFile??'output-calibrations.json');
async function refreshCalibration(){try{const raw=await readFile(calibrationPath,'utf8');if(raw===lastCalibrationText)return;const parsed=JSON.parse(raw);for(const [id,c] of Object.entries(parsed)){if(!cfg.devices.some(d=>d.id===id&&d.renderEnabled!==false)||!c||!Number.isFinite(c.outputLatencyMs)||c.outputLatencyMs<0||c.outputLatencyMs>500||!(c.measured===true||c.estimated===true))throw Error('invalid latency calibration entry')}for(const [id,c] of Object.entries(parsed))calibration.set(id,c);lastCalibrationText=raw}catch(error){if(error.code!=='ENOENT')console.error('speaker latency calibration rejected:',error.message)}}
await refreshCalibration();const calibrationTimer=setInterval(()=>refreshCalibration(),1000);calibrationTimer.unref();
const outputGains=new Map(),gainAllowed=new Set(cfg.devices.filter(d=>d.renderEnabled!==false).map(d=>d.id));
const gainPath=file(cfg.outputGainFile??'output-gains.json');let lastGainText=null;
async function refreshGains(){try{const raw=await readFile(gainPath,'utf8');if(raw!==lastGainText){updateOutputGains(JSON.parse(raw),gainAllowed,outputGains);lastGainText=raw}}catch(error){if(error.code!=='ENOENT')console.error('speaker gain config rejected:',error.message)}}
await refreshGains();
const outputCeilings=new Map();
if(cfg.outputCeilingConfigFile){
 const raw=await readFile(file(cfg.outputCeilingConfigFile));const ceiling=parseConfig(JSON.parse(raw)),sha=digest(raw);
 const inventory=JSON.parse(await readFile(file(cfg.outputCeilingInventoryFile))),receipts=JSON.parse(await readFile(file(cfg.outputCeilingReceiptFile)));
 if(!Array.isArray(inventory)||!Array.isArray(receipts)||cfg.legacyGroupCapRemoved!==true)throw Error('output ceiling migration incomplete');
 for(const e of inventory){
  const d=cfg.devices.find(x=>x.id===e.id&&x.outputUid===e.physicalUID&&x.renderEnabled!==false&&x.playback===true);
  if(!d||outputCeilings.has(e.id))throw Error('output ceiling enrollment mismatch');
  const result=verifyApplied(ceiling,e,receipts.find(r=>r.id===e.id),sha);
  if(!result.verified)throw Error('output ceiling adapter not verified for '+e.id);
  outputCeilings.set(e.id,result);
 }
 for(const d of cfg.devices.filter(x=>x.renderEnabled!==false&&x.playback===true))if(!outputCeilings.has(d.id))throw Error('missing final ceiling: '+d.id);
}
const gainTimer=setInterval(()=>refreshGains(),500);gainTimer.unref();
let duckActive=false;const duckPath=cfg.programDuckLeaseFile?file(cfg.programDuckLeaseFile):null;const intercomDuckPath=duckPath?resolve(dirname(duckPath),"intercom-program-duck.json"):null;const duckTimer=setInterval(()=>{duckActive=!!(duckPath&&(readDuckingLease(duckPath)||readDuckingLease(intercomDuckPath)))},25);duckTimer.unref();
const bridges=new Map(),scheduledBridges=new Set(),scheduledOnly=new Set();
// The capture manager's existing owner-local diagnostic lease. No request,
// no scheduled PCM (including the scheduled-only Toshiba lane).
const scheduledGate=createScheduledDiagnosticGate({path:duckPath?resolve(dirname(duckPath),'original-aec-diagnostics','active-lease.json'):null});
await scheduledGate.refresh();const scheduledGateTimer=setInterval(()=>scheduledGate.refresh(),100);scheduledGateTimer.unref();
function scheduledReferenceActive(deviceId){
 if(!scheduledBridges.has(deviceId))return false;
 if(!scheduledGate.active()){bridges.get(deviceId)?.suppressScheduled();return false}
 return true;
}
for(const b of cfg.physicalReferenceBridges??[]){
 if(!b.enabled)continue;
 const enrolled=cfg.devices.find(d=>d.id===b.deviceId&&d.outputUid===b.outputUid&&(d.groupReference===true||b.scheduledOnly===true&&b.scheduledReference===true)&&d.renderEnabled!==false&&d.playback===true);
 if(!enrolled||bridges.has(b.deviceId))throw Error('physical-reference device enrollment required');
 const token=(await readFile(file(b.tokenFile),'utf8')).trim();
 const lane=createPhysicalReferenceBridge({deviceId:b.deviceId,outputUid:b.outputUid,token,scheduledOnly:b.scheduledOnly===true});await lane.start();lane.presence(controller.snapshot());bridges.set(b.deviceId,lane);if(b.scheduledReference===true)scheduledBridges.add(b.deviceId);if(b.scheduledOnly===true)scheduledOnly.add(b.deviceId);
}
const sourceRoutes=new Map();function updateSourceRoutes(raw){const next=new Map();for(const [sourceId,streams] of Object.entries(raw??{})){const d=cfg.devices.find(x=>x.id===sourceId&&x.originCapture===true);if(!d||!streams||typeof streams!=='object')throw Error('source routing enrollment missing');for(const [streamId,policy] of Object.entries(streams)){if(!Object.hasOwn(d.originStreams??{'native-local':'program'},streamId)||!['group','origin-only','members'].includes(policy.mode)||policy.mode==='members'&&(!Array.isArray(policy.deviceIds)||policy.deviceIds.some(id=>!cfg.devices.some(x=>x.id===id&&x.playback===true&&x.renderEnabled!==false))))throw Error('invalid source route');next.set(JSON.stringify([sourceId,streamId]),policy)}}sourceRoutes.clear();for(const [k,v] of next)sourceRoutes.set(k,v)}
updateSourceRoutes(cfg.sourceRoutes);const routePath=cfg.sourceRouteFile?file(cfg.sourceRouteFile):null;let lastRouteText=null;const routeTimer=setInterval(async()=>{if(!routePath)return;try{const raw=await readFile(routePath,'utf8');if(raw!==lastRouteText){updateSourceRoutes(JSON.parse(raw));lastRouteText=raw}}catch(error){if(error.code!=='ENOENT')console.error('source route reload rejected',error.message)}},500);routeTimer.unref();
const transport=attachSpeakerTransport({controller,allowedDevices:cfg.devices,credentials:{cert,key,ca},bind:cfg.bind,port:cfg.port,calibration,allowActivation:cfg.allowActivation===true,requirePhysicalCalibration:cfg.requirePhysicalCalibration===true,requireAllMembersForActivation:cfg.requireAllMembersForActivation===true,maxClockUncertaintyMs:cfg.maxClockUncertaintyMs??5,outputGains,outputCeilings,sourceRoutes,duckActive:()=>duckActive,scheduledReferenceActive,onScheduledReference:scheduledBridges.size?(ref)=>{if(scheduledBridges.has(ref.deviceId)&&scheduledGate.active()){const lane=bridges.get(ref.deviceId);lane.presence(controller.snapshot());return lane.scheduled(ref)}return false}:null,onPhysicalReference:bridges.size?(ref)=>{const lane=bridges.get(ref.deviceId);if(lane&&!scheduledOnly.has(ref.deviceId)){lane.presence(controller.snapshot());return lane.forward(ref)}return false}:null});
await transport.start();
// Fixed owner-local original probe only. No arbitrary path/audio accepted.
let probeBusy=false;const probeRequest=file('quiet-probe.request.json'),probeResponse=file('quiet-probe.response.json');
async function pollProbe(){if(probeBusy)return;probeBusy=true;try{let raw;try{raw=await readFile(probeRequest,'utf8')}catch(e){if(e.code==='ENOENT')return;throw e}await unlink(probeRequest);const req=JSON.parse(raw);if(!req||typeof req.requestId!=='string'||Date.now()-req.createdAt>10000||req.fixture!=='quiet-original-020')throw Error('invalid or stale quiet probe request');const wav=await readFile(file('group-quiet-calibration-020.wav'));if(createHash('sha256').update(wav).digest('hex')!=='20f533f137a93227b947fd940754d0ce76f8007d284f60c4bbcae4f125011a2f'||wav.length!==44+115200*2)throw Error('fixed original calibration fixture integrity mismatch');const samples=new Float32Array(115200);for(let i=0;i<samples.length;i++)samples[i]=wav.readInt16LE(44+i*2)/32768;const result=transport.queueQuietProbes(req.device_ids,samples,req.requestId);await writeFile(probeResponse,JSON.stringify({ok:true,...result}));}catch(e){await writeFile(probeResponse,JSON.stringify({ok:false,error:e.message})).catch(()=>{})}finally{probeBusy=false}}
const probeTimer=setInterval(()=>pollProbe(),200);probeTimer.unref();
let writing=false;
async function publish(){if(writing)return;for(const lane of bridges.values())lane.presence(controller.snapshot());writing=true;try{const p=file(cfg.status),tmp=p+'.tmp';await writeFile(tmp,JSON.stringify({at:Date.now(),hubTimeMs:performance.now(),activationAllowed:cfg.allowActivation===true,maxClockUncertaintyMs:cfg.maxClockUncertaintyMs??5,timingBudget:groupTimingBudget,outputCalibration:Object.fromEntries(calibration),outputCeilings:Object.fromEntries([...outputCeilings].map(([id,v])=>[id,v.applied])),sourceRoutes:Object.fromEntries(sourceRoutes),quietProbeReceipts:transport.probeReceipts,scheduledReferenceLease:scheduledGate.status(),referenceBridgeStatus:Object.fromEntries([...bridges].map(([id,lane])=>[id,lane.status()])),clockShadow:speakerClockShadowStatus(transport.peers,performance.now()),...controller.snapshot()},null,2),{mode:0o600});await rename(tmp,p)}finally{writing=false}}
await publish();const commandWatcher=watchSpeakerGroupCommands({directory:file(cfg.commands??"commands"),command:args=>controller.command(args)});const timer=setInterval(()=>publish().catch(()=>{}),1000);
const lines=createInterface({input:process.stdin});
lines.on('line',async line=>{try{const msg=JSON.parse(line);const state=await controller.command(msg);console.log(JSON.stringify({ok:true,state}));await publish()}catch(e){console.log(JSON.stringify({ok:false,error:e.message}))}});
const close=()=>{clearInterval(timer);clearInterval(gainTimer);clearInterval(calibrationTimer);clearInterval(probeTimer);clearInterval(scheduledGateTimer);clearInterval(duckTimer);clearInterval(routeTimer);commandWatcher.close();transport.close();for(const lane of bridges.values())lane.close();process.exit(0)};process.on('SIGINT',close);process.on('SIGTERM',close);





