import {recordingScopes} from './recording-scopes.mjs';
import {randomUUID} from 'node:crypto';
// Existing PC publisher -> existing selected kiosk controller. Local private
// IPC only, no new microphone receiver or public endpoint. One room host.
import net from 'node:net';
import {roomCut} from './room-cut.mjs';
import {timingSafeEqual} from 'node:crypto';
import {acceptedGroup,exactHostGrant,allowedRecordingStem} from './group-host-authority.mjs';
export function createKioskHostSession({endpoint,token,destinationId,referenceSourceId,owner,ownerRpc,selectMic,bridge,policyFor=()=>({policy:'call-only',denoise:false}),getHostViewMode=()=>'full',clock=Date.now,authorityFreshMs=5000,onReceipt=()=>{},openBaseVoice=null,onUplinkFrame=()=>{},roomRecording=null,onUplinkEnd=()=>{},onHostState=()=>{},onDownlinkFrame=()=>{}}){
 if(!/^\\\\\.\\pipe\\housebot-intercom-kiosk-/.test(endpoint)||typeof token!=='string'||token.length<32||!destinationId||!referenceSourceId)throw Error('Exact private kiosk host capability required');
 let socket=null,server=null,call=null,busy=false,closed=false,ready=false,phase='offline',lastState=0,lastValidated=0;const sockets=new Set();
 const send=(s,m)=>{if(!s||s.destroyed)return false;if(s.writableLength>32768)return false;s.write(JSON.stringify(m)+'\n');return true};
 const equal=(a,b)=>a&&b&&a.sessionId===b.sessionId&&a.epoch===b.epoch;
  const active=()=>call?.admission;
 const barrier=recordingScopes();
 const usable=c=>!!c&&c===call&&phase==='connected'&&clock()-lastValidated<authorityFreshMs;
 function finishRecording(requestOwner,callId,live=()=>true){
  const c=call;
  if(requestOwner!==owner||!live()||!usable(c)||!c.group.members.some(r=>r.id===callId)||!c.group.recording.participantIds.length)
   return Promise.resolve({committed:false,reason:'not-active-or-not-recorded'});
  if(c.finish)return c.finish.promise;
  const id=randomUUID();let done;
  const promise=new Promise(resolve=>{done=resolve});
  const timer=setTimeout(()=>c.finish.resolve(false,'timeout'),1000);
  c.finish={id,promise,resolve(ok,reason){clearTimeout(timer);done({committed:ok,reason})}};
  if(!send(socket,{type:'finish-recording',id,sessionId:c.admission.sessionId,epoch:c.admission.epoch}))c.finish.resolve(false,'link-down');
  const roomResult=room.end(c.admission.callId,()=>usable(c)&&live());
  c.finish.promise=Promise.all([promise,roomResult]).then(([guest,room])=>({
   committed:guest.committed&&room.committed,guest,room
  }));
  return c.finish.promise;
 }
 const grantMessage=(x,a=x.admission)=>({type:'call',grant:x.grant,admission:a,hostViewMode:x.hostViewMode,destinationId,referenceSourceId,baseOutput:x.baseVoice?'rain-speaker':null,recording:x.group.recording,presentation:x.group.members.map(r=>({participantId:r.participantId,callerName:typeof r.callerName==='string'?r.callerName:''}))});
 let recordingStats={received:0,forwarded:0,persisted:0,rejected:0,stale:0,queueDropped:0},lastRecordingReport=0;let lastReferenceDropAt=0,lastReferenceDrops=0;const receipt=(reason,extra={})=>{try{onReceipt({kind:'host-lifecycle',reason,at:clock(),phase,...extra})}catch{}};
 function recordHealth(force=false){const t=clock();if(force||t-lastRecordingReport>=1000){lastRecordingReport=t;receipt('recording-stem-health',{...recordingStats})}}
 // End the Room side independently of Guest queue health. Only a matching
 // signed voluntary close can cut Room. A drop alone cannot end a session.
 function guestClose(c,msg,confirmed){
  if(!usable(c)||c.finish||!equal(msg,c.admission))return;
  const row=c.group.members.find(x=>x.participantId===msg.participantId&&x.recordingAudio&&x.recordingDisclosure&&!x.moderatedMuted);
  if(!row||!msg.trackSid||!Number.isSafeInteger(msg.graphRevision))return;
  const key=JSON.stringify([msg.participantId,msg.trackSid,msg.graphRevision]);
  const entries=c.closingTaps??=new Map();
  let pending=entries.get(key);
  if(!pending){
   let settle;
   const saved=new Promise(r=>{settle=r});
   const timer=setTimeout(()=>settle(false),650);
   pending={settle};entries.set(key,pending);
   const target={callId:row.id,sessionId:msg.sessionId,epoch:msg.epoch,participantId:msg.participantId,trackSid:msg.trackSid};
   const exact=()=>usable(c)&&!c.finish&&c.group.members.some(x=>x.id===row.id&&x.participantId===msg.participantId&&x.recordingAudio&&x.recordingDisclosure&&!x.moderatedMuted);
   void (async()=>{
    const request=await ownerRpc('owner-real-intercom-recording-receipt',target);
    if(!request?.closeId||!exact())return;
    const [result,guest]=await Promise.all([room.end(c.admission.callId,exact,560),saved]);
    if(!guest)receipt('recording-guest-incomplete');
    if(exact())await ownerRpc('owner-real-intercom-recording-receipt',{...target,closeId:request.closeId,roomCommitted:guest&&result.committed===true});
   })().catch(()=>receipt('recording-receipt-unavailable')).finally(()=>{clearTimeout(timer);entries.delete(key)});
  }
  if(typeof confirmed==='boolean')pending.settle(confirmed)
 }
 const deliveries=new Map();
 function noteDelivery(c,msg){
  const id=msg.id;
  let done;const wait=new Promise(resolve=>{done=resolve});
  const entry={c,wait,finish(ok){
   if(!deliveries.delete(id))return;
   clearTimeout(entry.timer);receipt(ok?'recording-receipt-written':'recording-receipt-unconfirmed');done(ok);
   guestClose(c,msg,ok&&msg.contiguous);
  }};
  entry.timer=setTimeout(()=>entry.finish(false),800);deliveries.set(id,entry);
 }
 const room=roomCut({authorityFreshMs,clock,receipt,send:m=>send(socket,m),
  current:()=>roomRecording&&call&&phase==='connected'&&ready&&socket&&!call.micWaiting&&
   clock()-lastState<5000&&clock()-lastValidated<authorityFreshMs&&
   call.group.members.every(r=>r.recordingAudio===true&&r.recordingDisclosure===true&&r.moderatedMuted!==true)?call.admission:null,
  store:(a,f)=>roomRecording.uplink(a,f),finalRoom:(a,f,end)=>roomRecording.finalRoom(a,f,end)});
 async function clear(reason='clear'){
  const c=call;room.reset();call=null;lastValidated=0;phase=socket?'idle':'offline';
  if(!c)return;
  c.finish?.resolve(false,'authority-ended');barrier.cancel(c);
  recordHealth(true);receipt(reason);
  // Tear down privileges and media immediately. Never drain after revocation.
  const waiting=[...deliveries.values()].filter(d=>d.c===c);
  if(waiting.length)try{onHostState({...c.admission,phase:'stopped'})}catch{}
  c.baseVoice?.end();c.off?.();bridge.end(owner);
  send(socket,{type:'end',sessionId:c.admission.sessionId,epoch:c.admission.epoch});
  // Only already committed receipts can delay the final close notification.
  if(waiting.length)await Promise.all(waiting.map(d=>d.wait));
  try{onUplinkEnd(c.admission,reason)}catch{}
 }
 async function bindMic(x,a,{rebind=false}={}){
  // Keep the accepted RTC room/track; only the authorized local capture
  // generation changes. Drop the old private pipe subscription first.
  room.reset();x.off?.();x.off=null;
  await bridge.activate(owner,a);if(call!==x)return false;
  if(rebind&&!send(socket,grantMessage(x,a)))throw Error("Mic rebind delivery unavailable");
  x.admission=a;x.off=await bridge.subscribe(owner,a,f=>{if(call!==x||!socket||x.admission.micGeneration!==a.micGeneration||x.admission.micId!==a.micId)return;const roomStamp=room.offer(a,f);
   if(send(socket,{type:"pcm",meta:f.meta,pcm:Buffer.from(f.pcm).toString("base64"),...(roomStamp?{roomStamp}:{})})){try{onUplinkFrame(a,f)}catch{}}else room.decline(roomStamp)});
  x.admission=a;return true
 }
 async function refresh(){
  if(closed||busy)return;busy=true;
  try{
   if(!socket||!ready){await clear('kiosk-not-ready');return}
   const rows=await ownerRpc('owner-real-intercom-list',{}),group=acceptedGroup(rows),r=group?.primary;
   if(!r){await clear('authority-terminal');return}
   if(equal(active(),r)){
        lastValidated=clock();const x=call;let mic;const mode=getHostViewMode();if(x.hostViewMode!==mode){x.hostViewMode=mode;send(socket,grantMessage(x))}
    if(x.group.key!==group.key){room.reset();
     const grant=await ownerRpc('owner-real-intercom-grant',{callId:r.id});
     if(!exactHostGrant(grant,group))throw Object.assign(Error('Exact group roster changed during refresh'),{transient:true});
     const previous=x.group,previousGrant=x.grant;x.group=group;x.grant=grant;
     if(!send(socket,grantMessage(x))){x.group=previous;x.grant=previousGrant;throw Object.assign(Error('Group roster update unavailable'),{transient:true})}
     receipt('accepted-roster-updated',{guests:group.members.length});
    }
    try{mic=await selectMic(null)}catch{if(!x.micWaiting){x.micWaiting=true;receipt("mic-waiting")}return}
    if(mic.id!==x.admission.micId){room.reset();if(!x.micWaiting){x.micWaiting=true;receipt("mic-identity-changed")}return}
    if(mic.generation!==x.admission.micGeneration||!x.off){
     const a={...x.admission,micGeneration:mic.generation};
     try{if(await bindMic(x,a,{rebind:true})){x.micWaiting=false;receipt("mic-generation-rebound")}}catch{if(!x.micWaiting){x.micWaiting=true;receipt("mic-rebind-retry")}}
    }else x.micWaiting=false;
    return
   }
   await clear('session-changed');const checkedAt=clock();const grant=await ownerRpc('owner-real-intercom-grant',{callId:r.id});if(!exactHostGrant(grant,group))throw Error('Accepted host grant unavailable');
   const mic=await selectMic(null),choice=policyFor(r.sessionId)||{};const a={sessionId:r.sessionId,epoch:r.epoch,callId:r.id,micId:mic.id,micGeneration:mic.generation,policy:choice.policy==='all-known'?'all-known':'call-only',denoise:choice.denoise===true};
   const x={admission:a,grant,group,off:null,baseVoice:null,hostViewMode:getHostViewMode()};call=x;lastValidated=checkedAt;recordingStats={received:0,forwarded:0,persisted:0,rejected:0,stale:0,queueDropped:0};lastRecordingReport=0;
   if(openBaseVoice&&a.policy==='all-known'){x.baseVoice=await openBaseVoice({...a,accepted:true},()=>call===x&&clock()-lastValidated<authorityFreshMs,receipt);if(call!==x){x.baseVoice?.end();return}receipt('base-voice-ready')}
   if(!await bindMic(x,a))return;
   if(!send(socket,grantMessage(x))){await clear();return}phase='accepted';receipt('accepted-host-start');
  }catch(error){const age=clock()-lastValidated;if(call&&socket&&ready&&error?.transient===true&&age>=0&&age<authorityFreshMs){receipt('authority-retry',{ageMs:age});}else{await clear(error?.transient===true?'authority-expired':'authority-error');phase='unavailable'}}finally{busy=false}
 }
 async function handle(s,m){
  if(socket!==s){const a=Buffer.from(typeof m?.token==='string'?m.token:''),b=Buffer.from(token);if(socket||m?.type!=='hello'||m.destinationId!==destinationId||a.length!==b.length||!timingSafeEqual(a,b)){s.destroy();return}socket=s;ready=true;lastState=clock();phase='idle';send(s,{type:'ready',destinationId,referenceSourceId});void refresh();return}
  if(m.type==='room-progress'&&call&&equal(m,call.admission)){room.accept(m);return}
  if(m.type==='state'){lastState=clock();if(m.ready===false){ready=false;await clear("kiosk-unready")}else ready=true;if(call&&equal(m,call.admission)&&['connected','waiting-gesture','unavailable'].includes(m.phase)){phase=m.phase;if(phase!=='connected')room.reset();try{onHostState({...call.admission,phase})}catch{}}return}
  if(m.type==='receipt'&&call&&m.destinationId===destinationId&&equal(m,call.admission)&&
     ['recording-tap-ending','recording-tap-incomplete'].includes(m.receipt?.type)){
   const h=m.receipt;
   guestClose(call,{sessionId:m.sessionId,epoch:m.epoch,participantId:h.participantId,trackSid:h.trackSid,graphRevision:Number(h.reason)},h.type==='recording-tap-incomplete'?false:undefined);
   return
  }
  if(m.type==='recording-receipt-written'){
   const d=deliveries.get(m.id);
   if(d&&m.destinationId===destinationId&&equal(m,d.c.admission))d.finish(m.ok===true);
   return
  }
  if(m.type==='recording-barrier'){
   const c=call;
   const reply=barrier.receive(c,m,h=>usable(c)&&m.destinationId===destinationId&&allowedRecordingStem(c.group,h));
   if(send(s,reply)&&reply.committed){noteDelivery(c,{...m,contiguous:reply.missingSourceFrames===0});receipt('recording-append-confirmed')}
   return
  }
  if(m.type==='finished-recording'){
   const c=call;if(!c?.finish||m.id!==c.finish.id||!equal(c.admission,m)||m.destinationId!==destinationId)return;
   const ok=usable(c)&&m.committed===true&&barrier.confirmed(c,c.group.recording.participantIds);
   c.finish.resolve(ok,ok?'committed':'incomplete');return
  }
  if(m.type==='recording-stem'){
   if(call&&barrier.sealed(call,m.meta))return;
   recordingStats.received++;const c=call,h=m.meta;
   if(!c||phase!=='connected'||clock()-lastValidated>=authorityFreshMs||!allowedRecordingStem(c.group,h)||h.destinationId!==destinationId||h.sourceClass!=='intercom'||h.clockBasis!=='browser-graph-sample-clock'||h.physicalVerified!==false||!Number.isFinite(h.sourceCreatedUtcMs)||clock()-h.sourceCreatedUtcMs>1000||clock()-h.sourceCreatedUtcMs< -20||h.format!=='f32le-interleaved'||h.rate!==48000||h.channels!==2||!Number.isSafeInteger(h.frames)||h.frames<1||h.frames>2048||!Number.isSafeInteger(h.startFrame)||typeof m.pcm!=='string'||m.pcm.length>22000){recordingStats.rejected++;if(Number.isFinite(h?.sourceCreatedUtcMs)&&clock()-h.sourceCreatedUtcMs>1000)recordingStats.stale++;recordHealth();return}
   const b=Buffer.from(m.pcm,'base64');if(b.length!==h.frames*8){recordingStats.rejected++;recordHealth();return}
   try{recordingStats.forwarded++;if(onDownlinkFrame(c.admission,h,new Uint8Array(b))===true){recordingStats.persisted++;barrier.mark(c,h)}}catch{recordingStats.rejected++}recordHealth();return;
  }
  if(m.type==="source"){
   const c=call,h=m.meta;if(!c?.baseVoice||!equal(h,c.admission)||h.destinationId!==destinationId||h.sourceRole!=="accepted-remote-audio"||h.sourceClass!=="intercom"||h.clockBasis!=="browser-graph-sample-clock"||h.physicalVerified!==false||!Number.isFinite(h.sourceCreatedUtcMs)||clock()-h.sourceCreatedUtcMs>150||clock()-h.sourceCreatedUtcMs< -20||h.format!=="f32le-interleaved"||h.rate!==48000||h.channels!==2||!Number.isSafeInteger(h.frames)||h.frames<1||h.frames>2048||typeof m.pcm!=="string"||m.pcm.length>22000)return;
   const b=Buffer.from(m.pcm,"base64");if(b.length!==h.frames*8)return;
   const x=new Float32Array(b.length/4);for(let i=0;i<x.length;i++)x[i]=b.readFloatLE(i*4);
   if(!c.baseVoice.offer(h,x)){if(clock()-lastReferenceDropAt>=1000){lastReferenceDropAt=clock();receipt("base-source-dropped",{dropped:lastReferenceDrops+1});lastReferenceDrops=0}else lastReferenceDrops++}
   return;
  }
  const a=active(),h=m.meta;if(m.type==='receipt'&&a&&equal(m,a)&&m.destinationId===destinationId&&['kiosk-closed','local-control-ended','local-control-retry','call-closed','kiosk-page-open','room-connected'].includes(m.receipt?.type)){receipt(m.receipt.type,{detail:typeof m.receipt.reason==='string'?m.receipt.reason.slice(0,80):null});return}if(m.type==='receipt'&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==='audio-graph-health'){const x=String(m.receipt.reason??'').match(/^tracks=(\d{1,3});muted=(\d{1,3});ended=(\d{1,3});taps=(\d{1,3});graphage=(-1|\d{1,8});recordage=(-1|\d{1,8});ctx=(running|suspended|closed|interrupted|unknown)$/);if(x){const [tracks,muted,ended,taps,graphAgeMs,recordAgeMs]=x.slice(1,7).map(Number);if(muted<=tracks&&ended<=tracks&&taps<=tracks)receipt('audio-graph-health',{tracks,muted,ended,taps,graphAgeMs,recordAgeMs,context:x[7]})}return}if(m.type==='receipt'&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==='recording-client'){const x=String(m.receipt.reason??'').match(/^off=(\d{1,9});sent=(\d{1,9});deny=(\d{1,9});stale=(\d{1,9});overflow=(\d{1,9});back=(\d{1,9});err=(\d{1,9});queue=(\d{1,5})$/);if(x){const [offered,sent,denied,stale,overflow,backpressure,transport,queue]=x.slice(1).map(Number);receipt('recording-client',{offered,sent,denied,stale,overflow,backpressure,transport,queue})}return}if(m.type==="receipt"&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==="uplink-latency"){const r=String(m.receipt.reason??"").match(/^n=(\d{1,6});age=(\d{1,5});max=(\d{1,5});lead=(\d{1,5});queue=(\d{1,5});drop=(\d{1,12})$/);if(r){const [frames,ageMs,maxAgeMs,scheduledLeadMs,queueMs,dropped]=r.slice(1).map(Number);receipt("uplink-latency",{frames,ageMs,maxAgeMs,scheduledLeadMs,queueMs,dropped})}return}
  if(m.type==="receipt"&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==="uplink-rtp"){const r=String(m.receipt.reason??"").match(/^pk=(\d{1,15});by=(\d{1,15});rtt=(\d{1,6}|na)$/);if(r)receipt("uplink-rtp",{packets:Number(r[1]),bytes:Number(r[2]),rttMs:r[3]==="na"?null:Number(r[3])});return}
  if(m.type==="receipt"&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==="audio-jitter"){const x=String(m.receipt.reason??"").match(/^ms=(\d{1,5}\.\d{2});count=(\d{1,12})$/);if(x)receipt("audio-jitter",{jitterBufferMeanMs:Number(x[1]),emitted:Number(x[2])});return}
  if(m.type==="receipt"&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==="audio-rtp"){const r=String(m.receipt.reason??"").match(/^pk=(\d{1,15});by=(\d{1,15});sm=(\d{1,15});en=(\d{1,12}\.\d{6});ctx=(running|suspended|closed)$/);if(r)receipt("audio-rtp",{packets:Number(r[1]),bytes:Number(r[2]),samples:Number(r[3]),energy:Number(r[4]),context:r[5]});return}if(m.type==="receipt"&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==="audio-meter"){const r=String(m.receipt.reason??"").match(/^rms=(\d\.\d{6});peak=(\d\.\d{6});n=(\d{1,7});nz=(\d{1,7});tracks=(\d{1,3});muted=(\d{1,3})$/);if(r){const [rms,peak,frames,nonzero,tracks,muted]=r.slice(1).map(Number);if(rms<=1&&peak<=1&&nonzero<=frames&&muted<=tracks)receipt("audio-meter",{rms,peak,frames,nonzero,tracks,muted})}return}if(m.type!=='reference'||call?.baseVoice||!a||!equal(h,a)||h.destinationId!==destinationId||h.referenceSourceId!==referenceSourceId||h.sourceClass!=='intercom'||h.referenceRole!=='call-managed-graph'||h.format!=='f32le-interleaved'||h.rate!==48000||h.channels!==2||!Number.isSafeInteger(h.frames)||h.frames<1||h.frames>2048||!Number.isSafeInteger(h.startFrame)||typeof m.pcm!=='string'||m.pcm.length>22000)return;
  const pcm=Buffer.from(m.pcm,'base64');if(pcm.length!==h.frames*8)return;
  try{for(let i=0;i<h.frames;i+=512){const n=Math.min(512,h.frames-i);await bridge.reference(owner,a,{...h,format:'f32le',frames:n,startFrame:h.startFrame+i,sequence:Math.floor((h.startFrame+i)/512),outputEstimateUtcMs:Number.isFinite(h.outputEstimateUtcMs)?h.outputEstimateUtcMs+i/48:null,discontinuityFrames:i===0?h.discontinuityFrames??0:0},pcm.subarray(i*8,(i+n)*8))}}catch(e){if(clock()-lastReferenceDropAt>=1000){lastReferenceDropAt=clock();receipt('reference-dropped',{dropCode:['owner-unavailable','admission-mismatch','control-offline','invalid-reference','reference-backpressure'].includes(e?.code)?e.code:'unknown',dropped:lastReferenceDrops+1});lastReferenceDrops=0}else lastReferenceDrops++}
 }
 const timer=setInterval(()=>{if(socket&&clock()-lastState>5000){receipt("kiosk-heartbeat-expired");socket.destroy();ready=false}if(call&&clock()-lastValidated>=authorityFreshMs){void clear("authority-expired")}void refresh()},750);timer.unref?.();
 return {finishRecording,async listen(){server=net.createServer(s=>{sockets.add(s);let buf='',serial=Promise.resolve(),queued=0,recordingQueued=0;s.setEncoding('utf8');s.on('data',chunk=>{buf+=chunk;let i;while((i=buf.indexOf('\n'))>=0){if(i>65536){receipt('kiosk-ipc-frame-too-large');s.destroy();return}const line=buf.slice(0,i);buf=buf.slice(i+1);let m;try{m=JSON.parse(line)}catch{receipt('kiosk-ipc-json-invalid');s.destroy();return}if(socket===s&&m.type==='state')lastState=clock();if(socket===s&&m.type==='recording-stem'&&(recordingQueued>=8||queued>=32)){recordingStats.queueDropped++;recordHealth();continue}if(socket===s&&(m.type==='reference'||m.type==='source')&&queued>=64){receipt('reference-backpressure');continue}const isRecording=socket===s&&m.type==='recording-stem';if(isRecording)recordingQueued++;queued++;serial=serial.then(()=>handle(s,m)).catch(()=>{receipt('kiosk-ipc-handler-error');s.destroy()}).finally(()=>{queued--;if(isRecording)recordingQueued--})}if(buf.length>65536){receipt('kiosk-ipc-incomplete-frame-too-large');s.destroy()}});s.on('error',()=>{});s.on('close',()=>{sockets.delete(s);if(socket===s){socket=null;ready=false;void clear('kiosk-disconnected')}})});await new Promise((r,j)=>{server.once('error',j);server.listen(endpoint,r)})},refresh,ready:()=>!!socket&&ready&&clock()-lastState<5000,status:()=>({destinationId,phase,ready:!!socket&&ready,sessionId:active()?.sessionId??null,epoch:active()?.epoch??null}),async close(){closed=true;clearInterval(timer);await clear();for(const s of sockets)s.destroy();if(server)await new Promise(r=>server.close(r))}};
}






