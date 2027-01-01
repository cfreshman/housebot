import tls from 'node:tls';
import {randomUUID} from 'node:crypto';
import {deflateRawSync,inflateRawSync} from 'node:zlib';
import {performance} from 'node:perf_hooks';
import {PlaybackClock,scheduleDeviceOutput} from './speaker-clock.mjs';
import {SpeakerMixer} from './speaker-mixer.voice.candidate.mjs';
const MAX_LINE=262144, BUFFER_MS=850, SEND_LEAD_MS=590;
const now=()=>performance.now();
const norm=s=>String(s).replace(/:/g,'').toUpperCase();
function encodePCM(x){return Buffer.from(x.buffer,x.byteOffset,x.byteLength).toString('base64')}
function decodePCM(s){if(typeof s!=='string'||s.length>MAX_LINE||s.length%4)throw Error('invalid PCM');const b=Buffer.from(s,'base64');if(b.length<8||b.length%8)throw Error('invalid stereo PCM');const x=new Float32Array(b.length/4);for(let i=0;i<x.length;i++)x[i]=b.readFloatLE(4*i);return x}
function send(socket,obj){if(socket.destroyed)return false;let body=null;if(Buffer.isBuffer(obj.pcmBinary)){body=obj.pcmBinary;const {pcmBinary,...rest}=obj;obj={...rest,pcmBytes:body.length}}const line=Buffer.from(JSON.stringify(obj)+'\n');const size=line.length+(body?.length??0);if(size>MAX_LINE||socket.writableLength+size>MAX_LINE*2){console.error('speaker socket backlog/oversize:',socket.writableLength,size);socket.destroy();return false}return socket.write(body?Buffer.concat([line,body]):line)}
function wirePCM(samples){const raw=Buffer.from(samples.buffer,samples.byteOffset,samples.byteLength),compressed=deflateRawSync(raw,{level:1});return compressed.length<raw.length?{pcmBinary:compressed,pcmEncoding:'deflate-f32le',pcmFrames:samples.length/2}:{pcmBinary:raw,pcmEncoding:'f32le',pcmFrames:samples.length/2}}
function decodeWire(m){if(m.pcmBinary){if(!Number.isInteger(m.pcmFrames)||m.pcmFrames<1||m.pcmFrames>4096)throw Error('invalid binary PCM frame count');const size=m.pcmFrames*8;const raw=m.pcmEncoding==='deflate-f32le'?inflateRawSync(m.pcmBinary,{maxOutputLength:size}):m.pcmEncoding==='f32le'?m.pcmBinary:null;if(!raw||raw.length!==size)throw Error('invalid binary PCM length');const x=new Float32Array(size/4);for(let i=0;i<x.length;i++)x[i]=raw.readFloatLE(i*4);return x}return m.silenceFrames===undefined?decodePCM(m.pcm):Number.isInteger(m.silenceFrames)&&m.silenceFrames>0&&m.silenceFrames<=4096&&m.pcm===undefined?new Float32Array(m.silenceFrames*2):(()=>{throw Error('invalid silence packet')})()}

export function stemIncluded(stem,deviceId,sourceRoutes){const policy=sourceRoutes.get(JSON.stringify([stem.sourceId,stem.routeKey]))??{mode:'group'};return policy.mode==='group'||policy.mode==='origin-only'&&stem.sourceId===deviceId||policy.mode==='members'&&policy.deviceIds.includes(deviceId);}
export function includedNonzeroSources(frame,deviceId,sourceRoutes){const seen=new Map();for(const stem of frame.stems){if(stemIncluded(stem,deviceId,sourceRoutes)&&stem.pcm.some(v=>v!==0)){const entry={sourceId:stem.sourceId,routeKey:stem.routeKey,sourceClass:stem.sourceClass};seen.set(JSON.stringify(entry),entry)}}return [...seen.values()];}
export function selectFrameForDevice(frame,deviceId,sourceRoutes){const chosen=new Float32Array(frame.samples.length);for(const stem of frame.stems){if(stemIncluded(stem,deviceId,sourceRoutes))for(let i=0;i<chosen.length;i++)chosen[i]+=stem.pcm[i];}for(let i=0;i<chosen.length;i++)chosen[i]=Math.max(-1,Math.min(1,chosen[i]));return chosen;}
export function attachSpeakerTransport({controller,allowedDevices,credentials,bind,port,clock=now,calibration=new Map(),allowActivation=false,requirePhysicalCalibration=false,requireAllMembersForActivation=false,maxClockUncertaintyMs=5,outputGains=new Map(),onPhysicalReference=null,onNativeMonitorPacket=null,nativeMonitorSources=new Map(),onScheduledReference=null,scheduledReferenceActive=()=>true,duckActive=()=>false,sourceRoutes=new Map()}){
 if(typeof bind!=='string'||!bind||!Number.isInteger(port)||port<0||port>65535)throw Error('explicit LAN bind required');
 // Device IDs are pinned in the existing enrollment registry, never trusted from payload.
 const pins=new Map(allowedDevices.map(d=>[norm(d.fingerprint256),d.id]));
 if(pins.size!==allowedDevices.length||[...pins.keys()].some(v=>!/^[A-F0-9]{64}$/.test(v)))throw Error('unique per-device certificate pins required');
 const peers=new Map(),mixers=new Map(),probeSlots=[],probeReceipts=[],sourceReceipts=new Map();
 const server=tls.createServer({...credentials,requestCert:true,rejectUnauthorized:true,minVersion:'TLSv1.3',maxVersion:'TLSv1.3',ALPNProtocols:['housebot-clock/1','housebot-media/1']},socket=>{
   const cert=socket.getPeerCertificate(),id=pins.get(norm(cert.fingerprint256));
   if(!socket.authorized||!id||controller.lookup(id)?.playback!==true){socket.destroy();return}
   if(socket.alpnProtocol==='housebot-clock/1'){
      const peer=peers.get(id);if(!peer||peer.clockSocket){socket.destroy();return}
      peer.clockSocket=socket;peer.pings.clear();socket.setNoDelay(true);socket.setEncoding('utf8');socket.setTimeout(15000,()=>socket.destroy());let pending='';
      socket.on('data',chunk=>{pending+=chunk;if(pending.length>MAX_LINE){socket.destroy();return}for(;;){const nl=pending.indexOf('\n');if(nl<0)break;const line=pending.slice(0,nl);pending=pending.slice(nl+1);try{const m=JSON.parse(line);if(m.type!=='clock')throw Error('clock-only lane');handle(peer,m)}catch{socket.destroy();return}}});
      socket.on('error',()=>socket.destroy());socket.on('close',()=>{if(peer.clockSocket===socket){peer.clockSocket=null;peer.pings.clear()}});send(socket,{type:'welcome',deviceId:id,lane:'clock'});return;
   }
   if(peers.has(id)){socket.destroy();return}
   const peer={id,socket,sessionId:randomUUID(),clock:new PlaybackClock({history:256,maxUncertaintyMs:maxClockUncertaintyMs}),prepared:false,armed:false,armPending:false,active:false,revision:-1,pings:new Set(),originFrames:0,renderFramesSent:0,lastTelemetry:0};
   peers.set(id,peer);controller.setActual(id,{online:true,ready:false,reason:'clock and renderer not yet verified'});
   let pending=Buffer.alloc(0),header=null;
   socket.setNoDelay(true);socket.setTimeout(15000,()=>{console.error("speaker media idle timeout:",peer.id);socket.destroy()});
   socket.on('data',chunk=>{
     pending=Buffer.concat([pending,chunk]);if(pending.length>MAX_LINE*2){console.error('speaker media receive backlog:',peer.id,pending.length);socket.destroy();return}
     for(;;){try{if(!header){const nl=pending.indexOf(10);if(nl<0)break;if(nl>MAX_LINE)throw Error('oversized media header');header=JSON.parse(pending.subarray(0,nl).toString('utf8'));pending=pending.subarray(nl+1);if(header.pcmBytes!==undefined&&(!Number.isInteger(header.pcmBytes)||header.pcmBytes<1||header.pcmBytes>4096*8||header.pcm!==undefined||header.silenceFrames!==undefined))throw Error('invalid binary PCM header')}
       if(header.pcmBytes!==undefined){if(pending.length<header.pcmBytes)break;header.pcmBinary=pending.subarray(0,header.pcmBytes);pending=pending.subarray(header.pcmBytes)}
       const message=header;header=null;handle(peer,message);
     }catch(error){console.error('speaker media message rejected:',peer.id,error.message);socket.destroy();return}}
   });
   socket.on('error',error=>{console.error('speaker media socket error:',peer.id,error.message);socket.destroy()});
   socket.on('close',()=>{console.error('speaker media closed:',peer.id);peer.clockSocket?.destroy();peers.delete(id);controller.setActual(id,{online:false,ready:false,reason:'disconnected'})});
   send(socket,{type:'welcome',deviceId:id,revision:controller.topology.revision});
 });
 function groupFor(topology,id){return Object.entries(topology.groups).find(([,ids])=>ids.includes(id))?.[0]??null;}
 function deactivatePeer(p,reason){if(p.active)console.error('speaker endpoint deactivated:',p.id,reason);p.active=false;p.prepared=false;p.armed=false;p.armPending=false;p.activationPending=false;p.revision=-1;p.nextOutputNs=null;p.originFrames=0;p.renderFramesSent=0;send(p.socket,{type:'deactivate'});controller.setActual(p.id,{online:true,ready:false,reason});}
 function deactivateAll(reason="topology/session changed"){mixers.clear();for(const p of peers.values())deactivatePeer(p,reason);}
 function reconcile(previous,next){
    for(const p of peers.values()){
       const oldGroup=previous?groupFor(previous,p.id):null,newGroup=groupFor(next,p.id),size=next.groups[newGroup]?.length??0;
       if(!p.active||oldGroup!==newGroup||size<2){if(p.revision!==-1)deactivatePeer(p,'membership changed');continue;}
       const old=controller.actual.get(p.id)??{};controller.setActual(p.id,{...old,revision:next.revision});
    }
    for(const id of mixers.keys())if(!next.groups[id]||next.groups[id].length<2||![...peers.values()].some(p=>p.active&&groupFor(next,p.id)===id))mixers.delete(id);
 }
 function handle(peer,m){
   if(m.type==='keepalive')return;
   if(m.type==='clock'){
      if(!peer.pings.delete(m.t0)||!peer.clock.observe(m.t0,m.t1,m.t2,clock()))return;
      {const old=controller.actual.get(peer.id)??{};controller.setActual(peer.id,{...old,clock:peer.clock.estimate(clock()),clockLane:peer.clockSocket?"dedicated-authenticated":"media-fallback"})}
      return;
   }
   if(m.type==='prepared'&&m.revision===peer.revision){
      const d=controller.lookup(peer.id);peer.prepared=m.deviceReady===true&&(d.originCapture!==true||m.originPrepared===true);peer.revision=m.revision;controller.setActual(peer.id,{online:true,ready:false,deviceVerified:m.deviceReady===true,rendererPrepared:false,originPrepared:m.originPrepared===true,revision:m.revision,alignment:calibration.get(peer.id)??null,clock:peer.clock.estimate(),reason:'device verified read-only; awaiting renderer arm'});return;
   }
   if(m.type==='armed'&&m.revision===peer.revision&&peer.armPending){
      peer.armed=m.rendererReady===true;const old=controller.actual.get(peer.id)??{};controller.setActual(peer.id,{...old,rendererPrepared:peer.armed,reason:'renderer armed; awaiting all group endpoints'});return;
   }
   if(m.type==='active'&&m.revision===peer.revision&&peer.activationPending){
      peer.active=m.activated===true;peer.voiceOriginReady=m.voiceOriginReady===true&&Object.values(controller.lookup(peer.id).originStreams??{}).includes('voice');
      const measured=calibration.get(peer.id),fit=peer.clock.estimate(),device=controller.lookup(peer.id),renderEnabled=device.renderEnabled!==false;
      controller.setActual(peer.id,{online:true,ready:peer.active&&fit?.synced,originActive:peer.active&&device.originCapture===true,voiceOriginReady:peer.voiceOriginReady,renderActive:peer.active&&renderEnabled,revision:controller.topology.revision,alignment:renderEnabled?measured:null,clock:fit});
      return;
   }
   if(m.type==='render-ack'&&m.revision===peer.revision&&peer.active&&controller.lookup(peer.id).renderEnabled!==false){
      if(!Number.isSafeInteger(m.framesAccepted)||m.framesAccepted<0||m.framesAccepted>peer.renderFramesSent)return;
      const old=controller.actual.get(peer.id)??{};controller.setActual(peer.id,{...old,rendererFramesAccepted:m.framesAccepted,deadlineTelemetry:m.deadlineTelemetry??null});return;
   }
   if(m.type==='renderer-receipt'&&m.revision===peer.revision&&peer.active&&controller.lookup(peer.id).renderEnabled!==false){
      const receipt=m.receipt;if(!receipt||!Number.isSafeInteger(receipt.hostNs)||!Number.isSafeInteger(receipt.scheduledNs))return;
      const old=controller.actual.get(peer.id)??{};controller.setActual(peer.id,{...old,firstNativeRender:{...receipt,basis:'local-native-host-time',observedAt:Date.now()}});return;
   }
   if(m.type==='native-physical-monitor-packet'){
      // Existing certificate-pinned media lane, never source mixer or clock lane.
      const source=nativeMonitorSources.get(peer.id),b=m.pcmBinary;
      if(!source||m.endpointUid!==source||!peer.active||!onNativeMonitorPacket)return;
      if(typeof m.captureId!=='string'||!/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(m.captureId)||m.rate!==16000||m.channels!==2||m.encoding!=='native-v2-s16le'||!Buffer.isBuffer(b)||b.length<76)return;
      const frames=b.readUInt32LE(16), flags=b.readUInt32LE(20);
      if(!frames||frames>4096||flags>3||b.length!==72+frames*4)return;
      onNativeMonitorPacket({deviceId:peer.id,endpointUid:source,captureId:m.captureId,header:b.subarray(0,72),payload:b.subarray(72),arrivalHubMs:clock()});return;
   }
   if(m.type==='physical-reference'){
      if(m.revision!==peer.revision||!peer.active||controller.lookup(peer.id).renderEnabled===false||controller.lookup(peer.id).groupReference!==true)return;
      if(m.channels!==1||m.rate!==48000||!Number.isFinite(m.localTimeMs)||!Number.isSafeInteger(m.flags)||m.flags<0||m.flags>1||typeof m.pcm!=='string'||m.pcm.length>MAX_LINE)return;
      const pcm=Buffer.from(m.pcm,'base64');if(!pcm.length||pcm.length%4||pcm.length>4096*4)return;
      const time=peer.clock.localToHub(m.localTimeMs);if(time===null)return;
      // Reference lane is explicitly downstream-only. It never calls the source mixer.
      const queued=onPhysicalReference?onPhysicalReference({deviceId:peer.id,kind:'physical-render-reference',captureTimeMs:time,rate:48000,channels:1,discontinuity:!!m.flags,pcm}):false;
      const old=controller.actual.get(peer.id)??{};controller.setActual(peer.id,{...old,physicalReference:{source:'post-mix',lastReceivedAt:Date.now(),forwarded:!!onPhysicalReference,queued:queued===true}});return;
   }
   if(m.type==='origin'){
      if(!peer.active||m.revision!==peer.revision)return; if(controller.lookup(peer.id)?.originCapture!==true)throw Error('endpoint is receive-only');
      const group=Object.entries(controller.topology.groups).find(([,ids])=>ids.includes(peer.id));if(!group||!mixers.has(group[0]))return;
      const captureTimeMs=peer.clock.localToHub(m.localTimeMs);if(captureTimeMs===null)return;
      const estimate=peer.clock.estimate();
      // Input measured sample rate is in endpoint host-clock seconds.
      const device=controller.lookup(peer.id);const classes=device.originStreams??{'native-local':'program'};const sourceClass=Object.hasOwn(classes,m.streamId)?classes[m.streamId]:null;if(!['program','voice'].includes(sourceClass))throw Error('unenrolled origin stream');
      if(sourceClass==='voice'&&!peer.voiceOriginReady)throw Error('voice source not verified');
      const samples=decodeWire(m);const logical=JSON.stringify([peer.id,m.streamId]);let seen=sourceReceipts.get(logical);if(!seen){seen=new Map();sourceReceipts.set(logical,seen)}
      const captureIdentity=JSON.stringify([m.localTimeMs,samples.length/2]);const nowHub=clock();for(const [id,at] of seen)if(nowHub-at>10000)seen.delete(id);
      if(seen.has(captureIdentity)){peer.duplicateOriginPackets=(peer.duplicateOriginPackets??0)+1;return;}
      if(nowHub-captureTimeMs>3000){peer.staleOriginPackets=(peer.staleOriginPackets??0)+1;return;}
      const accepted=mixers.get(group[0]).push({kind:'local-origin',sourceId:peer.id,streamId:JSON.stringify([peer.sessionId,m.streamId]),epoch:m.epoch,sequence:m.sequence,captureTimeMs,samples,sourceClass,routeKey:m.streamId,rate:m.rate*estimate.slope},clock());
      const mixer=mixers.get(group[0]);peer.sourceShiftMs=mixer.sourceShiftFrames/48;peer.sourceRejected=mixer.dropped;
      if(accepted){seen.set(captureIdentity,nowHub);peer.originFrames+=samples.length/2;peer.lastOriginAt=Date.now();peer.streamRms??={};peer.streamRms[m.streamId]={rms:Math.sqrt(samples.reduce((sum,x)=>sum+x*x,0)/samples.length),at:Date.now()};peer.originRms=Math.max(0,...Object.values(peer.streamRms).filter(x=>Date.now()-x.at<1000).map(x=>x.rms));}
      return;
   }
   if(['prepared','armed','active','render-ack','renderer-receipt'].includes(m.type))return;throw Error('unsupported endpoint message');
 }
 function queueQuietProbes(deviceIds,samples,requestId){
   if(!Array.isArray(deviceIds)||deviceIds.length<1||deviceIds.length>3||new Set(deviceIds).size!==deviceIds.length||!(samples instanceof Float32Array)||samples.length!==115200||samples.some(v=>!Number.isFinite(v)||Math.abs(v)>.0201))throw Error('invalid fixed quiet probe');
   let gid=groupFor(controller.topology,deviceIds[0]);if(!gid||deviceIds.some(id=>groupFor(controller.topology,id)!==gid||!peers.get(id)?.active||controller.lookup(id)?.renderEnabled===false))throw Error('all probe targets must be active in one group');
   const groupPeers=controller.topology.groups[gid].map(id=>peers.get(id)).filter(Boolean);if(groupPeers.some(p=>controller.lookup(p.id)?.originCapture===true&&(p.originRms??1)>.00002))throw Error('source must be quiet before calibration');
   const mixer=mixers.get(gid);if(!mixer)throw Error('group timeline unavailable');if(probeSlots.length)throw Error('probe already scheduled');probeReceipts.length=0;
   const first=mixer.next+180;
   for(let i=0;i<deviceIds.length;i++){const index=first+i*180;probeSlots.push({id:requestId+':'+deviceIds[i],deviceId:deviceIds[i],groupId:gid,index,samples,blocks:120,started:false});}
   return {requestId,groupId:gid,targets:deviceIds,firstFrameIndex:first,spacingMs:1800,sourcePeak:.02};
 }
 let lastRevision=-1,lastPing=0,lastTopology=null,lastDuck=0;
 const timer=setInterval(()=>{
   try{
    const t=clock(),topology=controller.topology;
    if(lastRevision!==topology.revision){reconcile(lastTopology,topology);lastRevision=topology.revision;lastTopology=structuredClone(topology);}
    for(const p of peers.values())if(t-p.lastTelemetry>1000&&p.active){p.lastTelemetry=t;const old=controller.actual.get(p.id)??{};controller.setActual(p.id,{...old,originFramesReceived:p.originFrames,duplicateOriginPackets:p.duplicateOriginPackets??0,staleOriginPackets:p.staleOriginPackets??0,lastOriginAt:p.lastOriginAt??null,originRms:p.originRms??null,originStreamRms:p.streamRms??{},sourceShiftMs:p.sourceShiftMs??0,sourceRejected:p.sourceRejected??0,renderFramesSent:p.renderFramesSent,preGainRms:p.lastPreGainRms??null,postGainRms:p.lastPostGainRms??null,schedulingErrorMs:p.schedulingErrorMs??null,outputGain:outputGains.get(p.id)?.snapshot()??{targetDb:0,instantaneousDb:0},lastRenderAt:p.lastRenderAt??null})}
    if(t-lastPing>100){lastPing=t;for(const p of peers.values()){for(const old of p.pings)if(t-old>10000)p.pings.delete(old);p.pings.add(t);send(p.clockSocket??p.socket,{type:'clock',t0:t});if(p.clockSocket)send(p.socket,{type:'keepalive'})}}
    if(t-lastDuck>250){lastDuck=t;const active=!!duckActive();for(const p of peers.values())if(p.active&&p.clockSocket&&controller.lookup(p.id)?.directProgramDuck===true)send(p.clockSocket,{type:'program-duck',active,ttlMs:1500});}
    for(const [id,ids] of Object.entries(topology.groups)){
      const enrolled=ids.map(d=>peers.get(d)).filter(Boolean);
      if(enrolled.length<2)continue;
      // Existing active destinations stay live while a new endpoint prepares or re-connects.
      for(const p of enrolled)if(p.active&&!p.clock.estimate(t)?.synced)deactivatePeer(p,'clock uncertainty exceeded operational budget');
      for(const p of enrolled)if(!p.active&&p.revision===-1&&p.clock.estimate(t)?.synced){p.revision=topology.revision;send(p.socket,{type:'prepare',revision:p.revision,renderEnabled:controller.lookup(p.id).renderEnabled!==false,originCapture:controller.lookup(p.id).originCapture===true,originStreams:controller.lookup(p.id).originStreams??{"native-local":"program"},outputUid:controller.lookup(p.id).outputUid??null})}
      const isVerified=p=>p.prepared&&p.clock.estimate(t)?.synced&&(controller.lookup(p.id).renderEnabled===false?controller.lookup(p.id).originCapture===true:(calibration.get(p.id)?.measured===true||!requirePhysicalCalibration&&calibration.get(p.id)?.estimated===true)&&Number.isFinite(calibration.get(p.id)?.outputLatencyMs));
      const active=enrolled.filter(p=>p.active),verified=enrolled.filter(isVerified);
      if(!allowActivation){if(active.length)for(const p of active)deactivatePeer(p,'group disabled');continue;}
      if(!active.length&&((requireAllMembersForActivation&&verified.length!==ids.length)||verified.length<2))continue;
      for(const p of verified)if(controller.lookup(p.id).renderEnabled!==false&&!p.armed&&!p.armPending){p.armPending=true;send(p.socket,{type:'arm',revision:p.revision})}
      const candidates=verified.filter(p=>controller.lookup(p.id).renderEnabled===false||p.armed);
      if(!active.length&&((requireAllMembersForActivation&&candidates.length!==ids.length)||candidates.length<2))continue;
      if(!mixers.has(id))mixers.set(id,new SpeakerMixer({startMs:Math.ceil((t+BUFFER_MS)/10)*10,bufferMs:BUFFER_MS,maxBufferMs:3000,preserveOrdered:true,rebufferLeadMs:SEND_LEAD_MS,duckActive}));
      for(const p of candidates)if(!p.active&&!p.activationPending){p.activationPending=true;send(p.socket,{type:'activate',revision:p.revision})}
      const receivers=enrolled.filter(p=>p.active&&controller.lookup(p.id).renderEnabled!==false);if(!receivers.length)continue;
      const mixer=mixers.get(id);
      while(mixer.startMs+mixer.next*10-t<=SEND_LEAD_MS){
        const frame=mixer.take(t);if(!frame)break;const frameIndex=mixer.next-1;
        for(let i=probeSlots.length-1;i>=0;i--){const q=probeSlots[i];if(q.groupId===id&&frameIndex>=q.index+q.blocks)probeSlots.splice(i,1);}
        const probe=probeSlots.find(q=>q.groupId===id&&frameIndex>=q.index&&frameIndex<q.index+q.blocks);
        const sourceBusy=probe&&frame.samples.some(v=>Math.abs(v)>.0002);if(sourceBusy){probeReceipts.push({probeId:probe.id,status:'aborted-source-active'});probeSlots.splice(0,probeSlots.length);}

        for(const p of receivers){
          const idealLocalTimeMs=scheduleDeviceOutput({groupTimeMs:frame.groupTimeMs,clock:p.clock,outputLatencyMs:calibration.get(p.id).outputLatencyMs});
          const localTimeMs=idealLocalTimeMs===null?null:Math.max(Math.round(idealLocalTimeMs*1e6),p.nextOutputNs??0)/1e6;
          if(localTimeMs!==null){p.schedulingErrorMs=localTimeMs-idealLocalTimeMs;p.nextOutputNs=Math.round(localTimeMs*1e6)+Math.round(frame.samples.length/2*1e9/frame.rate);}
          if(localTimeMs===null){deactivatePeer(p,'clock lost');continue}
          const gain=outputGains.get(p.id);let chosen=selectFrameForDevice(frame,p.id,sourceRoutes);
          if(probe&&!sourceBusy&&p.id===probe.deviceId){chosen=probe.samples.subarray((frameIndex-probe.index)*960,(frameIndex-probe.index+1)*960);if(!probe.started){probe.started=true;const h=clock(),wall=Date.now();probeReceipts.push({probeId:probe.id,deviceId:p.id,status:'scheduled',groupTimeMs:frame.groupTimeMs,expectedArrivalUtcMs:wall+frame.groupTimeMs-h,hubWallAnchorMs:wall,hubClockAnchorMs:h,idealLocalTimeMs,localTimeMs,clock:p.clock.estimate(h),outputLatencyMs:calibration.get(p.id).outputLatencyMs,outputGainDb:gain?.snapshot().targetDb??0,sourcePeak:.02});}}
          const output=gain?gain.apply(chosen):chosen;p.lastPreGainRms=Math.sqrt(chosen.reduce((sum,v)=>sum+v*v,0)/chosen.length);p.lastPostGainRms=Math.sqrt(output.reduce((sum,v)=>sum+v*v,0)/output.length);send(p.socket,{type:'render',revision:p.revision,localTimeMs,idealLocalTimeMs,groupTimeMs:frame.groupTimeMs,hubSendLeadMs:frame.groupTimeMs-clock(),rate:frame.rate,...(output.every(v=>v===0)?{silenceFrames:output.length/2}:wirePCM(output))});if(onScheduledReference&&!p.socket.destroyed){try{if(scheduledReferenceActive(p.id)){const h=clock(),wall=Date.now(),native=p.clock.localToHub(localTimeMs);if(Number.isFinite(native))onScheduledReference({kind:"scheduled-render-reference",deviceId:p.id,outputUid:controller.lookup(p.id).outputUid,frameIndex,groupTargetTimeMs:frame.groupTimeMs,nativeWriteHubMs:native,hubWallAnchorMs:wall,hubClockAnchorMs:h,rate:frame.rate,channels:2,includedNonzeroSources:probe&&!sourceBusy&&p.id===probe.deviceId?[{sourceId:"owner-calibration",routeKey:"quiet-original-020",sourceClass:"calibration"}]:includedNonzeroSources(frame,p.id,sourceRoutes),pcm:Buffer.from(output.buffer,output.byteOffset,output.byteLength)})}}catch{}}p.renderFramesSent+=frame.samples.length/2;p.lastRenderAt=Date.now();
        }
      }
    }
   }catch(error){deactivateAll("scheduler: "+error.message)}
 },5);timer.unref();
 return {server,queueQuietProbes,probeReceipts,start:()=>new Promise((resolve,reject)=>{server.once('error',reject);server.listen(port,bind,resolve)}),close:()=>{clearInterval(timer);deactivateAll();for(const p of peers.values())p.socket.destroy();server.close()},peers};
}
export const speakerTransportFixture={encodePCM,decodePCM,wirePCM,decodeWire};
export const groupTimingBudget={sourceBufferMs:BUFFER_MS,sendLeadMs:SEND_LEAD_MS,maxMixerHorizonMs:3000};












