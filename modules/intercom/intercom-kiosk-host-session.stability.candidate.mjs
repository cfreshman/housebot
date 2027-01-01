// Existing PC publisher -> existing selected kiosk controller. Local private
// IPC only, no new microphone receiver or public endpoint. One room host.
import net from 'node:net';
import {timingSafeEqual} from 'node:crypto';
export function createKioskHostSession({endpoint,token,destinationId,referenceSourceId,owner,ownerRpc,selectMic,bridge,policyFor=()=>({policy:'call-only',denoise:false}),clock=Date.now,authorityFreshMs=5000,onReceipt=()=>{},openBaseVoice=null,onUplinkFrame=()=>{},onUplinkEnd=()=>{}}){
 if(!/^\\\\\.\\pipe\\housebot-intercom-kiosk-/.test(endpoint)||typeof token!=='string'||token.length<32||!destinationId||!referenceSourceId)throw Error('Exact private kiosk host capability required');
 let socket=null,server=null,call=null,busy=false,closed=false,ready=false,phase='offline',lastState=0,lastValidated=0;const sockets=new Set();
 const send=(s,m)=>{if(!s||s.destroyed)return false;if(s.writableLength>32768)return false;s.write(JSON.stringify(m)+'\n');return true};
 const equal=(a,b)=>a&&b&&a.sessionId===b.sessionId&&a.epoch===b.epoch;
 const active=()=>call?.admission;
 let lastReferenceDropAt=0,lastReferenceDrops=0;const receipt=(reason,extra={})=>{try{onReceipt({kind:'host-lifecycle',reason,at:clock(),phase,...extra})}catch{}};
 async function clear(reason='clear'){const c=call;call=null;lastValidated=0;if(c)receipt(reason);if(c){try{onUplinkEnd(c.admission)}catch{}c.baseVoice?.end();c.off?.();bridge.end(owner);send(socket,{type:'end',sessionId:c.admission.sessionId,epoch:c.admission.epoch})}phase=socket?'idle':'offline'}
 async function bindMic(x,a,{rebind=false}={}){
  // Keep the accepted RTC room/track; only the authorized local capture
  // generation changes. Drop the old private pipe subscription first.
  x.off?.();x.off=null;
  await bridge.activate(owner,a);if(call!==x)return false;
  if(rebind&&!send(socket,{type:"call",grant:x.grant,admission:a,destinationId,referenceSourceId,baseOutput:x.baseVoice?"rain-speaker":null}))throw Error("Mic rebind delivery unavailable");
  x.admission=a;x.off=await bridge.subscribe(owner,a,f=>{if(call!==x||!socket||x.admission.micGeneration!==a.micGeneration||x.admission.micId!==a.micId)return;if(send(socket,{type:"pcm",meta:f.meta,pcm:Buffer.from(f.pcm).toString("base64")})){try{onUplinkFrame(a,f)}catch{}}});
  x.admission=a;return true
 }
 async function refresh(){
  if(closed||busy)return;busy=true;
  try{
   if(!socket||!ready){await clear('kiosk-not-ready');return}
   const rows=await ownerRpc('owner-real-intercom-list',{}),r=rows.find(x=>x.state==='accepted'&&x.sessionId&&Number.isSafeInteger(x.epoch));
   if(!r){await clear('authority-terminal');return}
   if(equal(active(),r)){
    lastValidated=clock();const x=call;let mic;
    try{mic=await selectMic(null)}catch{if(!x.micWaiting){x.micWaiting=true;receipt("mic-waiting")}return}
    if(mic.id!==x.admission.micId){if(!x.micWaiting){x.micWaiting=true;receipt("mic-identity-changed")}return}
    if(mic.generation!==x.admission.micGeneration||!x.off){
     const a={...x.admission,micGeneration:mic.generation};
     try{if(await bindMic(x,a,{rebind:true})){x.micWaiting=false;receipt("mic-generation-rebound")}}catch{if(!x.micWaiting){x.micWaiting=true;receipt("mic-rebind-retry")}}
    }else x.micWaiting=false;
    return
   }
   await clear('session-changed');const checkedAt=clock();const grant=await ownerRpc('owner-real-intercom-grant',{callId:r.id});if(!grant?.accepted||grant.role!=='resident'||!equal(grant,r))throw Error('Accepted host grant unavailable');
   const mic=await selectMic(null),choice=policyFor(r.sessionId)||{};const a={sessionId:r.sessionId,epoch:r.epoch,callId:r.id,micId:mic.id,micGeneration:mic.generation,policy:choice.policy==='all-known'?'all-known':'call-only',denoise:choice.denoise===true};
   const x={admission:a,grant,off:null,baseVoice:null};call=x;lastValidated=checkedAt;
   if(openBaseVoice&&a.policy==='all-known'){x.baseVoice=await openBaseVoice({...a,accepted:true},()=>call===x&&clock()-lastValidated<authorityFreshMs,receipt);if(call!==x){x.baseVoice?.end();return}receipt('base-voice-ready')}
   if(!await bindMic(x,a))return;
   if(!send(socket,{type:'call',grant,admission:a,destinationId,referenceSourceId,baseOutput:x.baseVoice?'rain-speaker':null})){await clear();return}phase='accepted';receipt('accepted-host-start');
  }catch(error){const age=clock()-lastValidated;if(call&&socket&&ready&&error?.transient===true&&age>=0&&age<authorityFreshMs){receipt('authority-retry',{ageMs:age});}else{await clear(error?.transient===true?'authority-expired':'authority-error');phase='unavailable'}}finally{busy=false}
 }
 async function handle(s,m){
  if(socket!==s){const a=Buffer.from(typeof m?.token==='string'?m.token:''),b=Buffer.from(token);if(socket||m?.type!=='hello'||m.destinationId!==destinationId||a.length!==b.length||!timingSafeEqual(a,b)){s.destroy();return}socket=s;ready=true;lastState=clock();phase='idle';send(s,{type:'ready',destinationId,referenceSourceId});void refresh();return}
  if(m.type==='state'){lastState=clock();if(m.ready===false){ready=false;await clear("kiosk-unready")}else ready=true;if(call&&equal(m,call.admission)&&['connected','waiting-gesture','unavailable'].includes(m.phase))phase=m.phase;return}
  if(m.type==="source"){
   const c=call,h=m.meta;if(!c?.baseVoice||!equal(h,c.admission)||h.destinationId!==destinationId||h.sourceRole!=="accepted-remote-audio"||h.sourceClass!=="intercom"||h.clockBasis!=="browser-graph-sample-clock"||h.physicalVerified!==false||!Number.isFinite(h.sourceCreatedUtcMs)||clock()-h.sourceCreatedUtcMs>150||clock()-h.sourceCreatedUtcMs< -20||h.format!=="f32le-interleaved"||h.rate!==48000||h.channels!==2||!Number.isSafeInteger(h.frames)||h.frames<1||h.frames>2048||typeof m.pcm!=="string"||m.pcm.length>22000)return;
   const b=Buffer.from(m.pcm,"base64");if(b.length!==h.frames*8)return;
   const x=new Float32Array(b.length/4);for(let i=0;i<x.length;i++)x[i]=b.readFloatLE(i*4);
   if(!c.baseVoice.offer(h,x)){if(clock()-lastReferenceDropAt>=1000){lastReferenceDropAt=clock();receipt("base-source-dropped",{dropped:lastReferenceDrops+1});lastReferenceDrops=0}else lastReferenceDrops++}
   return;
  }
  const a=active(),h=m.meta;if(m.type==="receipt"&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==="uplink-latency"){const r=String(m.receipt.reason??"").match(/^n=(\d{1,6});age=(\d{1,5});max=(\d{1,5});lead=(\d{1,5});queue=(\d{1,5});drop=(\d{1,12})$/);if(r){const [frames,ageMs,maxAgeMs,scheduledLeadMs,queueMs,dropped]=r.slice(1).map(Number);receipt("uplink-latency",{frames,ageMs,maxAgeMs,scheduledLeadMs,queueMs,dropped})}return}
  if(m.type==="receipt"&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==="uplink-rtp"){const r=String(m.receipt.reason??"").match(/^pk=(\d{1,15});by=(\d{1,15});rtt=(\d{1,6}|na)$/);if(r)receipt("uplink-rtp",{packets:Number(r[1]),bytes:Number(r[2]),rttMs:r[3]==="na"?null:Number(r[3])});return}
  if(m.type==="receipt"&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==="audio-jitter"){const x=String(m.receipt.reason??"").match(/^ms=(\d{1,5}\.\d{2});count=(\d{1,12})$/);if(x)receipt("audio-jitter",{jitterBufferMeanMs:Number(x[1]),emitted:Number(x[2])});return}
  if(m.type==="receipt"&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==="audio-rtp"){const r=String(m.receipt.reason??"").match(/^pk=(\d{1,15});by=(\d{1,15});sm=(\d{1,15});en=(\d{1,12}\.\d{6});ctx=(running|suspended|closed)$/);if(r)receipt("audio-rtp",{packets:Number(r[1]),bytes:Number(r[2]),samples:Number(r[3]),energy:Number(r[4]),context:r[5]});return}if(m.type==="receipt"&&a&&equal(m,a)&&m.destinationId===destinationId&&m.receipt?.type==="audio-meter"){const r=String(m.receipt.reason??"").match(/^rms=(\d\.\d{6});peak=(\d\.\d{6});n=(\d{1,7});nz=(\d{1,7});tracks=(\d{1,3});muted=(\d{1,3})$/);if(r){const [rms,peak,frames,nonzero,tracks,muted]=r.slice(1).map(Number);if(rms<=1&&peak<=1&&nonzero<=frames&&muted<=tracks)receipt("audio-meter",{rms,peak,frames,nonzero,tracks,muted})}return}if(m.type!=='reference'||call?.baseVoice||!a||!equal(h,a)||h.destinationId!==destinationId||h.referenceSourceId!==referenceSourceId||h.sourceClass!=='intercom'||h.referenceRole!=='call-managed-graph'||h.format!=='f32le-interleaved'||h.rate!==48000||h.channels!==2||!Number.isSafeInteger(h.frames)||h.frames<1||h.frames>2048||!Number.isSafeInteger(h.startFrame)||typeof m.pcm!=='string'||m.pcm.length>22000)return;
  const pcm=Buffer.from(m.pcm,'base64');if(pcm.length!==h.frames*8)return;
  try{for(let i=0;i<h.frames;i+=512){const n=Math.min(512,h.frames-i);await bridge.reference(owner,a,{...h,format:'f32le',frames:n,startFrame:h.startFrame+i,sequence:Math.floor((h.startFrame+i)/512),outputEstimateUtcMs:Number.isFinite(h.outputEstimateUtcMs)?h.outputEstimateUtcMs+i/48:null,discontinuityFrames:i===0?h.discontinuityFrames??0:0},pcm.subarray(i*8,(i+n)*8))}}catch(e){if(clock()-lastReferenceDropAt>=1000){lastReferenceDropAt=clock();receipt('reference-dropped',{dropCode:['owner-unavailable','admission-mismatch','control-offline','invalid-reference','reference-backpressure'].includes(e?.code)?e.code:'unknown',dropped:lastReferenceDrops+1});lastReferenceDrops=0}else lastReferenceDrops++}
 }
 const timer=setInterval(()=>{if(socket&&clock()-lastState>5000){receipt("kiosk-heartbeat-expired");socket.destroy();ready=false}if(call&&clock()-lastValidated>=authorityFreshMs){void clear("authority-expired")}void refresh()},750);timer.unref?.();
 return {async listen(){server=net.createServer(s=>{sockets.add(s);let buf='',serial=Promise.resolve(),queued=0;s.setEncoding('utf8');s.on('data',chunk=>{buf+=chunk;if(buf.length>65536){s.destroy();return}let i;while((i=buf.indexOf('\n'))>=0){const line=buf.slice(0,i);buf=buf.slice(i+1);let m;try{m=JSON.parse(line)}catch{s.destroy();return}if(socket===s&&m.type==='state')lastState=clock();if(socket===s&&(m.type==='reference'||m.type==='source')&&queued>=64){receipt('reference-backpressure');continue}queued++;serial=serial.then(()=>handle(s,m)).catch(()=>s.destroy()).finally(()=>queued--)}});s.on('error',()=>{});s.on('close',()=>{sockets.delete(s);if(socket===s){socket=null;ready=false;void clear('kiosk-disconnected')}})});await new Promise((r,j)=>{server.once('error',j);server.listen(endpoint,r)})},refresh,ready:()=>!!socket&&ready&&clock()-lastState<5000,status:()=>({destinationId,phase,ready:!!socket&&ready,sessionId:active()?.sessionId??null,epoch:active()?.epoch??null}),async close(){closed=true;clearInterval(timer);await clear();for(const s of sockets)s.destroy();if(server)await new Promise(r=>server.close(r))}};
}



