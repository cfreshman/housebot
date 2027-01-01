import {createDecodedWriterRole} from './decoded-writer-role.transport-candidate.mjs';
import net from 'node:net';
import {timingSafeEqual,createHmac} from 'node:crypto';
export const PIPE="\\\\.\\pipe\\housebot-browser-fast-audio-v1";
const tokenOK=t=>typeof t==='string'&&/^[a-f0-9]{64}$/i.test(t);
const equal=(a,b)=>tokenOK(a)&&tokenOK(b)&&timingSafeEqual(Buffer.from(a,'hex'),Buffer.from(b,'hex'));
const sourceOK=s=>typeof s==='string'&&/^browser-[a-f0-9]{24}$/.test(s);
const epochOK=s=>typeof s==='string'&&/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(s);
export function createBrowserFastBridge({token,pipe=PIPE,referenceSources=[],authorizeRtc=async()=>false,onControllerState=()=>{}}){
 if(!tokenOK(token))throw Error('Owner-local fast audio capability required');
 let subscriber=null,controller=null,server=null;const controllerCredential=createHmac("sha256",Buffer.from(token,"hex")).update("housebot-owner-rtc-control/v1").digest("hex");const grants=new Map(),references=new Set(referenceSources),ownerEpochs=new Map(),ownerRevisions=new Map(),controlEpochs=new Map();
 function grant(viewer,receipt){if(receipt?.ok!==true||receipt.type!=='registered')return;
  grants.set(viewer,new Set(receipt.sources.filter(x=>x.kind==='microphone'&&sourceOK(x.sourceId)).map(x=>x.sourceId)));
 }
 function send(o){if(!subscriber||subscriber.destroyed)return false;const data=JSON.stringify(o)+'\n';if(subscriber.writableLength+data.length>96*1024)return false;subscriber.write(data);return true}
 const epochKey=g=>g.sourceId+'\0'+g.sourceEpoch+'\0'+g.epoch;
 async function updateOwnerEpoch(g,lease){
  if(g?.op!=='microphone.live.owner'||g.receiverOnly!==true||g.e2eeRequired!==true||!sourceOK(g.sourceId)||typeof g.sourceEpoch!=='string'||typeof g.epoch!=='string')return false;
  const k=epochKey(g),revision=(ownerRevisions.get(k)||0)+1;ownerRevisions.set(k,revision);const allowed=lease?.allowed===true&&lease.epoch===g.epoch&&lease.sourceEpoch===g.sourceEpoch&&Number.isFinite(lease.validForMs)&&lease.validForMs>0&&lease.validForMs<=1500&&Number.isFinite(lease.validUntilUtcMs)&&lease.validUntilUtcMs>Date.now();
  const authorized=allowed&&await authorizeRtc(g);if(ownerRevisions.get(k)!==revision)return false;
  if(!authorized){
   ownerEpochs.delete(k);if(!send({type:'owner-epoch-state',sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,rtcEpoch:g.epoch,allowed:false,validUntilUtcMs:0,clockBasis:'owner-authority-wall-anchor'}))subscriber?.destroy();return false;
  }
  const m={type:'owner-epoch-state',sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,rtcEpoch:g.epoch,allowed:true,validUntilUtcMs:Math.min(lease.validUntilUtcMs,Date.now()+lease.validForMs),clockBasis:'owner-authority-wall-anchor'};
  for(const [id,v]of ownerEpochs)if(v.sourceId===g.sourceId&&id!==k)ownerEpochs.delete(id);
  ownerEpochs.set(k,m);if(!send(m))subscriber?.destroy();return true;
 }
 const rtcWriter=createDecodedWriterRole({authorize:authorizeRtc,sendToSharedPipe:send});
 function offer(viewer,m,body){const n=m.sampleCount,r=m.sampleRate,c=m.channels;
  if(!grants.get(viewer)?.has(m.sourceId)||!epochOK(m.epoch)||m.type!=='audio-fast'||m.format!=='f32le'||!Number.isSafeInteger(m.sequence)||m.sequence<0||!Number.isSafeInteger(m.sampleTime)||m.sampleTime<0||!Number.isInteger(r)||r<8000||r>192000||!Number.isInteger(c)||c<1||c>8||!Number.isInteger(n)||n<1||n>Math.ceil(r*.035)||body.length!==n*c*4||!Number.isFinite(m.observedAtMs)||!Number.isFinite(m.monotonicMs))throw Error('Invalid enrolled fast microphone frame');
  const dsp=Object.fromEntries(['echoCancellation','noiseSuppression','autoGainControl'].map(k=>[k,typeof m.provenance?.[k]==='boolean'?m.provenance[k]:null]));
  const accepted=send({type:'browser-fast-pcm',sourceId:m.sourceId,epoch:m.epoch,sequence:m.sequence,sampleTime:m.sampleTime,sampleCount:n,sampleRate:r,channels:c,format:'f32le',observedAtMs:m.observedAtMs,monotonicMs:m.monotonicMs,receivedUtcMs:Date.now(),provenance:dsp,pcm:Buffer.from(body).toString('base64')});
  return {ok:true,type:'audio-fast-receipt',accepted,sourceId:m.sourceId,epoch:m.epoch,sequence:m.sequence};
 }
 // Only an explicitly enrolled trusted local voice gateway may supply its
 // own managed digital reference; no browser microphone packet can invoke it.
 function offerReference(ref){if(ref?.clockBasis!=='browser-digital-graph-output-estimate'||ref.physicalVerified!==false||!sourceOK(ref.sourceId)||!references.has(ref.sourceId)||!Number.isFinite(ref.gatewayWallAnchorMs)||!Number.isFinite(ref.gatewayMonotonicAnchorMs)||!Number.isSafeInteger(ref.sequence)||!Number.isSafeInteger(ref.startFrame)||ref.rate!==48000||ref.channels!==2||ref.format!=='f32le'||!Number.isFinite(ref.hubOutputEstimateMs)||!Number.isFinite(ref.clockUncertaintyMs)||!(ref.pcm instanceof Uint8Array)||ref.pcm.length!==ref.frames*8||ref.frames<1||ref.frames>8192)return false;
  return send({...ref,type:'browser-digital-reference',pcm:Buffer.from(ref.pcm).toString('base64')});
 }
 function offerPresence({sourceId,active,session,revision}){if(!references.has(sourceId)||typeof active!=='boolean'||typeof session!=='string'||!Number.isSafeInteger(revision))return false;return send({type:'browser-digital-presence',sourceId,active,session,revision})}
 function validDirectSdp(v,type,transport){
  if(v?.type!==type||typeof v.sdp!=='string'||v.sdp.length>16000||v.sdp.includes('\0'))return false;
  const sections=v.sdp.split(/\r?\nm=/).slice(1);const audio=sections.filter(x=>x.startsWith('audio ')),data=sections.filter(x=>x.startsWith('application '));
  if(transport==='direct-webrtc-pcm')return audio.length===0&&data.length===1&&sections.length===1;
  return audio.length===1&&data.length<=1&&sections.length===audio.length+data.length&&new RegExp('(?:^|\\r?\\n)a='+ (type==='offer'?'sendonly':'recvonly') +'(?:\\r?\\n|$)').test(audio[0]);
 }
 function controllerMessage(m){
  if(!m||!['owner-sensor-audio-state','owner-sensor-audio-closed','owner-sensor-audio-answer'].includes(m.type)||!sourceOK(m.sourceId)||typeof m.sourceEpoch!=='string'||typeof m.epoch!=='string')return false;
  const k=epochKey(m),known=controlEpochs.get(k);if(!known)return false;
  if(m.type==='owner-sensor-audio-answer'){
   if(!['direct-webrtc','direct-webrtc-pcm'].includes(known.transport)||!validDirectSdp(m.answer,'answer',known.transport))return false;
   try{onControllerState({type:m.type,sourceId:m.sourceId,sourceEpoch:m.sourceEpoch,epoch:m.epoch,answer:m.answer});return true}catch{return false}
  }
  if(m.type==='owner-sensor-audio-closed')controlEpochs.delete(k);
  if(m.type==='owner-sensor-audio-state'&&(!['receiver-connected-awaiting-decoded','owner-decoded'].includes(m.phase)||!Number.isSafeInteger(m.decodedSamples)||m.decodedSamples<0))return false;
  try{onControllerState({type:m.type,sourceId:m.sourceId,sourceEpoch:m.sourceEpoch,epoch:m.epoch,phase:m.phase,decodedSamples:m.decodedSamples??0,reason:typeof m.reason==='string'?m.reason.slice(0,80):undefined});return true}catch{return false}
 }
 function attachController(s){
  if(controller&&!controller.destroyed)return false;
  controller=s;let pending='';s.on('close',()=>{if(controller===s){controller=null;controlEpochs.clear();try{onControllerState({type:'owner-rtc-controller-disconnected'})}catch{}}});
  s.on('data',b=>{pending+=b.toString('utf8');if(pending.length>32768){s.destroy();return}let ix;while((ix=pending.indexOf('\n'))>=0){let m;try{m=JSON.parse(pending.slice(0,ix))}catch{s.destroy();return}pending=pending.slice(ix+1);if(!controllerMessage(m)){s.destroy();return}}});
  s.write('{"type":"owner-rtc-controller-authenticated"}\n');return true
 }
 function sendController(m){
  if(!controller||controller.destroyed||!m||!['owner-sensor-audio-open','owner-sensor-audio-lease','owner-sensor-audio-close'].includes(m.type))return false;
  const g=m.type==='owner-sensor-audio-open'?m.grant:m;
  if(!sourceOK(g?.sourceId)||typeof g.sourceEpoch!=='string'||typeof g.epoch!=='string')return false;
  if(m.type==='owner-sensor-audio-open'&&(g.op!=='microphone.live.owner'||g.receiverOnly!==true||g.e2eeRequired!==true||!tokenOK(m.writerCapability)))return false;
  const k=epochKey(g);
  if(m.type==='owner-sensor-audio-open'&&['direct-webrtc','direct-webrtc-pcm'].includes(g.transport)&&!validDirectSdp(m.offer,'offer',g.transport))return false;
  if(m.type!=='owner-sensor-audio-open'&&!controlEpochs.has(k))return false;
  const data=JSON.stringify(m)+'\n';if(data.length>32768||controller.writableLength+data.length>65536)return false;
  if(m.type==="owner-sensor-audio-open")controlEpochs.set(k,{transport:g.transport});
  controller.write(data);return true;
 }
 async function start(){server=net.createServer(s=>{let data='';const timer=setTimeout(()=>s.destroy(),1000);s.on('error',()=>{});s.on('close',()=>{clearTimeout(timer);if(subscriber===s)subscriber=null});s.on('data',function auth(b){data+=b.toString('ascii');if(data.length>100){s.destroy();return}if(!data.endsWith('\n'))return;clearTimeout(timer);if(data.startsWith('ctl ')){s.off('data',auth);if(!equal(data.trim().slice(4),controllerCredential)||!attachController(s))s.destroy();return}if(data.startsWith('rtc ')){s.off('data',auth);if(!rtcWriter.accept(s,data.trim().slice(4)))s.destroy();return}if(!equal(data.trim(),token)){s.destroy();return}if(subscriber&&!subscriber.destroyed){s.destroy();return}s.off('data',auth);subscriber=s;s.write('{"type":"browser-fast-authenticated"}\n');for(const m of ownerEpochs.values())if(m.validUntilUtcMs>Date.now())send(m)})});await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(pipe,resolve)});}
 return {start,grant,offer,offerReference,offerPresence,sendController,get controllerReady(){return !!controller&&!controller.destroyed},get ready(){return !!subscriber&&!subscriber.destroyed},updateOwnerEpoch,openRtcEpoch:rtcWriter.openEpoch,closeRtcEpoch(g){updateOwnerEpoch(g,{allowed:false});rtcWriter.closeEpoch(g)},clear(){grants.clear();ownerEpochs.clear();ownerRevisions.clear();subscriber?.destroy();rtcWriter.clear()},close(){ownerEpochs.clear();ownerRevisions.clear();rtcWriter.clear();subscriber?.destroy();controller?.destroy();server?.close();grants.clear()}};
}



