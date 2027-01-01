// Internal owner publisher gate, called by exact authenticated controller IPC.
// No listener; same browser-fast pipe send function injected by existing bridge.
import {randomUUID} from 'node:crypto';
export function createOwnerRtcDecodedGate({authorize,send,clock=Date.now}){
 const states=new Map();
 async function install(a){
   if(a?.op!=='microphone.live.owner'||a.receiverOnly!==true||a.e2eeRequired!==true||!(await authorize(a)))throw Error('owner source epoch denied');
   const key=a.sourceId+'\0'+a.epoch;states.set(key,{grant:{...a},trackSid:null,generation:0,streamEpoch:null,last:null});return true;
 }
 function remove(a){states.delete(a.sourceId+'\0'+a.epoch)}
 async function offer(a,m,body){
   const s=states.get(a.sourceId+'\0'+a.epoch);
   if(!s||s.grant.sourceEpoch!==a.sourceEpoch||m.sourceId!==a.sourceId||m.sourceEpoch!==a.sourceEpoch||m.rtcEpoch!==a.epoch||m.publisherIdentity!==s.grant.publisherIdentity||m.encrypted!==true||m.clockBasis!=='rtc-decoded-receiver'||!(await authorize(s.grant)))return {accepted:false,reason:'owner-epoch-denied'};
   if(typeof m.trackSid!=='string'||!m.trackSid||m.trackSid.length>150||!Number.isSafeInteger(m.receiverGeneration)||m.receiverGeneration<1||!Number.isSafeInteger(m.sequence)||m.sequence<0||!Number.isSafeInteger(m.sampleTime)||m.sampleTime<0||!Number.isSafeInteger(m.sampleCount)||m.sampleCount<1||!Number.isInteger(m.sampleRate)||m.sampleRate<8000||m.sampleRate>192000||m.sampleCount>Math.ceil(m.sampleRate*.035)||!Number.isInteger(m.channels)||m.channels<1||m.channels>8||m.format!=='f32le'||!Number.isFinite(m.decodedMonotonicMs)||!(body instanceof Uint8Array)||body.length!==m.sampleCount*m.channels*4)return{accepted:false,reason:'invalid-decoded-frame'};
   if(states.get(a.sourceId+'\0'+a.epoch)!==s)return {accepted:false,reason:'owner-epoch-revoked'};
   if((s.trackSid&&s.trackSid!==m.trackSid)||m.receiverGeneration<s.generation)return {accepted:false,reason:'stale-decoder-identity'};
   if(s.trackSid!==m.trackSid||s.generation!==m.receiverGeneration){s.trackSid=m.trackSid;s.generation=m.receiverGeneration;s.streamEpoch=randomUUID();s.last=null}
   if(s.last&&(m.sequence<=s.last.sequence||m.sampleTime<s.last.sampleEnd))return {accepted:false,reason:'duplicate-or-overlap'};
   const gap=s.last?m.sampleTime!==s.last.sampleEnd||m.sequence!==s.last.sequence+1:false;
   // Real discontinuity propagated by sample/sequence to existing assembler.
   s.last={sequence:m.sequence,sampleEnd:m.sampleTime+m.sampleCount};
   const accepted=send({type:'browser-fast-pcm',sourceId:m.sourceId,epoch:s.streamEpoch,originSourceEpoch:m.sourceEpoch,rtcEpoch:m.rtcEpoch,receiverGeneration:m.receiverGeneration,trackSid:m.trackSid,clockBasis:'rtc-decoded-receiver',nativeClockVerified:false,sequence:m.sequence,sampleTime:m.sampleTime,sampleCount:m.sampleCount,sampleRate:m.sampleRate,channels:m.channels,format:'f32le',receivedUtcMs:clock(),monotonicMs:m.decodedMonotonicMs,pcm:Buffer.from(body).toString('base64')});
   return {accepted:accepted===true,gap,sourceId:m.sourceId,sourceEpoch:m.sourceEpoch,epoch:m.rtcEpoch,sequence:m.sequence};
 }
 return {install,remove,offer};
}

