import net from 'node:net';
import {timingSafeEqual} from 'node:crypto';
export const MAX_BACKLOG=128*1024, SCHEDULED_CAP=16*1024; const MAX_AUTH=160;
const PIPE='\\\\.\\pipe\\housebot-physical-render-reference-v1';
const validToken=t=>typeof t==='string'&&/^[a-f0-9]{64}$/i.test(t);
function safeEqual(a,b){return validToken(a)&&validToken(b)&&timingSafeEqual(Buffer.from(a,'hex'),Buffer.from(b,'hex'))}
export class PhysicalReferenceLane {
 constructor({deviceId,outputUid,send}) {
  if(typeof deviceId!=='string'||!deviceId||typeof outputUid!=='string'||!outputUid)throw Error('enrolled physical output identity required');
  this.deviceId=deviceId;this.outputUid=outputUid;this.send=send;this.active=false;this.revision=-1;this.epoch=0;this.sequence=0;this.scheduledSequence=0;
 }
 presence(snapshot,force=false) {
  const active=!!snapshot?.groups?.some(g=>g.active_render_members?.includes(this.deviceId));
  const revision=Number.isSafeInteger(snapshot?.revision)?snapshot.revision:-1;
  if(active!==this.active||revision!==this.revision){this.active=active;this.revision=revision;this.epoch++;this.sequence=0;this.scheduledSequence=0;force=true}
  if(force)this.send({type:'physical-reference-presence',deviceId:this.deviceId,outputUid:this.outputUid,active:this.active,revision:this.revision,epoch:this.epoch});
 }
 scheduled(ref) {
  if(!this.active||ref?.deviceId!==this.deviceId||ref.kind!=='scheduled-render-reference'||ref.outputUid!==this.outputUid||ref.rate!==48000||ref.channels!==2||!Number.isSafeInteger(ref.frameIndex)||!Number.isFinite(ref.groupTargetTimeMs)||!Number.isFinite(ref.nativeWriteHubMs)||!Number.isFinite(ref.hubWallAnchorMs)||!Number.isFinite(ref.hubClockAnchorMs)||!Buffer.isBuffer(ref.pcm)||ref.pcm.length!==480*2*4)return false;
  if(!Array.isArray(ref.includedNonzeroSources)||ref.includedNonzeroSources.length>16||ref.includedNonzeroSources.some(x=>!x||typeof x.sourceId!=="string"||typeof x.routeKey!=="string"||!["voice","program"].includes(x.sourceClass)))return false;
  for(let i=0;i<ref.pcm.length;i+=4){const v=ref.pcm.readFloatLE(i);if(!Number.isFinite(v)||Math.abs(v)>1.001)return false}
  return this.send({type:'scheduled-render-reference',verified:false,deviceId:this.deviceId,outputUid:this.outputUid,revision:this.revision,epoch:this.epoch,sequence:this.scheduledSequence++,frameIndex:ref.frameIndex,rate:48000,channels:2,format:'f32le',groupTargetTimeMs:ref.groupTargetTimeMs,nativeWriteHubMs:ref.nativeWriteHubMs,hubWallAnchorMs:ref.hubWallAnchorMs,hubClockAnchorMs:ref.hubClockAnchorMs,clockBasis:'planned acoustic target and native write schedule; not actual physical reference',includedNonzeroSources:ref.includedNonzeroSources,pcm:ref.pcm.toString('base64')});
 }
 forward(ref) {
  if(!this.active||ref?.deviceId!==this.deviceId||ref.kind!=='physical-render-reference'||ref.rate!==48000||ref.channels!==1||!Number.isFinite(ref.captureTimeMs)||!Buffer.isBuffer(ref.pcm)||ref.pcm.length<4||ref.pcm.length%4||ref.pcm.length>4096*4)return false;
  for(let i=0;i<ref.pcm.length;i+=4)if(!Number.isFinite(ref.pcm.readFloatLE(i)))return false;
  return this.send({type:'physical-render-reference',deviceId:this.deviceId,outputUid:this.outputUid,revision:this.revision,epoch:this.epoch,sequence:this.sequence++,rate:48000,channels:1,format:'f32le',captureTimeMs:ref.captureTimeMs,discontinuity:!!ref.discontinuity,clockBasis:'group hub monotonic mapped from native renderer clock; not acoustic emission time',pcm:ref.pcm.toString('base64')});
 }
}
export function physicalReferencePipe(deviceId){if(typeof deviceId!=="string"||!/^[a-z][a-z0-9-]{0,63}$/.test(deviceId))throw Error("invalid enrolled reference device ID");return PIPE+"-"+deviceId;}
/** Injectable local writer; queued is not a consumption receipt.
 * Optional diagnostic PCM never consumes the primary emergency backlog.
 */
export function createPriorityReferenceWriter({getSubscriber,onPrimaryOverflow,scheduledOnly=false}) {
 const stats={physicalQueued:0,physicalBytes:0,physicalNoSubscriber:0,physicalOverflow:0,
  scheduledQueued:0,scheduledBytes:0,scheduledNoSubscriber:0,scheduledBackpressureDropped:0,
  scheduledLeaseSuppressed:0,controlQueued:0,controlOverflow:0,writeBackpressure:0,maxQueuedBytes:0,connections:0,disconnects:0};
 function send(obj){
  const isScheduled=obj.type==='scheduled-render-reference',isPhysical=obj.type==='physical-render-reference';
  const s=getSubscriber();
  if(!s||s.destroyed){if(isScheduled)stats.scheduledNoSubscriber++;else if(isPhysical)stats.physicalNoSubscriber++;return false}
  // A scheduled-only lane has no physical traffic to reserve, but still
  // drops diagnostic frames instead of disconnecting its subscriber.
  if(isScheduled && s.writableLength>= (scheduledOnly?MAX_BACKLOG-SCHEDULED_CAP:SCHEDULED_CAP)){stats.scheduledBackpressureDropped++;return false}
  const data=JSON.stringify(obj)+'\n',bytes=Buffer.byteLength(data);
  const pending=s.writableLength+bytes;
  if(isScheduled && pending>(scheduledOnly?MAX_BACKLOG-SCHEDULED_CAP:SCHEDULED_CAP)){stats.scheduledBackpressureDropped++;return false}
  if(pending>MAX_BACKLOG){
   if(isPhysical)stats.physicalOverflow++;else stats.controlOverflow++;
   onPrimaryOverflow(s);return false;
  }
  const writable=s.write(data);if(!writable)stats.writeBackpressure++;
  stats.maxQueuedBytes=Math.max(stats.maxQueuedBytes,pending);
  if(isScheduled){stats.scheduledQueued++;stats.scheduledBytes+=bytes}
  else if(isPhysical){stats.physicalQueued++;stats.physicalBytes+=bytes}
  else stats.controlQueued++;
  return true;
 }
 return {send,stats};
}
export function createPhysicalReferenceBridge({deviceId,outputUid,token,pipe=physicalReferencePipe(deviceId),scheduledOnly=false}) {
 if(!validToken(token))throw Error('owner-local reference capability required');
 if(pipe!==physicalReferencePipe(deviceId))throw Error('dedicated per-device local named pipe required');
 let subscriber=null,pendingSocket=null,latestSnapshot=null;
 const writer=createPriorityReferenceWriter({getSubscriber:()=>subscriber,onPrimaryOverflow:s=>{s.destroy();if(subscriber===s)subscriber=null},scheduledOnly});
 const send=writer.send;
 const lane=new PhysicalReferenceLane({deviceId,outputUid,send});
 const server=net.createServer(socket=>{
  if(subscriber||pendingSocket){socket.destroy();return}
  pendingSocket=socket;let auth='',authenticated=false;
  socket.setTimeout(2500,()=>socket.destroy());
  function initial(data){
   auth+=data.toString('ascii');
   if(auth.length>MAX_AUTH){socket.destroy();return}
   const i=auth.indexOf('\n');if(i<0)return;
   if(i!==auth.length-1||!safeEqual(auth.slice(0,i).trim(),token)){socket.destroy();return}
   socket.off('data',initial);socket.on('data',()=>socket.destroy());socket.setTimeout(0);
   pendingSocket=null;subscriber=socket;authenticated=true;writer.stats.connections++;
   send({type:'physical-reference-authenticated',deviceId,outputUid});
   lane.presence(latestSnapshot,true);
  }
  socket.on('data',initial);
  socket.on('error',()=>{});
  socket.on('close',()=>{if(authenticated)writer.stats.disconnects++;if(subscriber===socket)subscriber=null;if(pendingSocket===socket)pendingSocket=null});
 });
 return {
   async start(){await new Promise((ok,fail)=>{server.once('error',fail);server.listen(pipe,()=>{server.removeListener('error',fail);ok()})})},
   presence(snapshot){latestSnapshot=snapshot;lane.presence(snapshot)},
   forward(ref){return lane.forward(ref)},
   scheduled(ref){return lane.scheduled(ref)},
   suppressScheduled(){writer.stats.scheduledLeaseSuppressed++},
   status(){return {...writer.stats,authenticated:!!subscriber&&!subscriber.destroyed,active:lane.active,epoch:lane.epoch,physicalNextSequence:lane.sequence,scheduledNextSequence:lane.scheduledSequence,queuedBytes:subscriber?.writableLength??0}},
   close(){subscriber?.destroy();pendingSocket?.destroy();server.close()},
 };
}





