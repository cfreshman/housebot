// Internal owner publisher gate, called by exact authenticated controller IPC.
// No listener; same browser-fast pipe send function injected by existing bridge.
import {randomUUID} from 'node:crypto';
export function createOwnerRtcDecodedGate({authorize,send,clock=Date.now}){
 const states=new Map();
 async function install(a){
   if(a?.op!=='microphone.live.owner'||a.receiverOnly!==true||a.e2eeRequired!==true||!(await authorize(a)))throw Error('owner source epoch denied');
   const key=a.sourceId+'\0'+a.epoch;states.set(key,{grant:{...a},trackSid:null,generation:0,captureGeneration:0,streamEpoch:null,last:null});return true;
 }
 function remove(a){states.delete(a.sourceId+'\0'+a.epoch)}
 async function offer(a,m,body){
   const s=states.get(a.sourceId+'\0'+a.epoch);
   if(!s||s.grant.sourceEpoch!==a.sourceEpoch||m.sourceId!==a.sourceId||m.sourceEpoch!==a.sourceEpoch||m.rtcEpoch!==a.epoch||m.publisherIdentity!==s.grant.publisherIdentity||m.encrypted!==true||!(await authorize(s.grant)))return {accepted:false,reason:'owner-epoch-denied'};
   const directPcm=s.grant.transport==='direct-webrtc-pcm';
   if(directPcm?(m.transport!=='direct-webrtc-pcm'||m.encryption!=='dtls-sctp-direct'||m.clockBasis!=='browser-capture-sample-clock'||typeof m.captureStreamId!=='string'||!m.captureStreamId||m.captureStreamId.length>150||!Number.isSafeInteger(m.captureGeneration)||m.captureGeneration<1||!Number.isFinite(m.captureMonotonicMs)):(m.clockBasis!=='rtc-decoded-receiver'||s.grant.transport==='direct-webrtc'&&(m.transport!=='direct-webrtc'||m.encryption!=='dtls-srtp-direct')))return {accepted:false,reason:'owner-transport-identity-denied'};
   const streamId=directPcm?m.captureStreamId:m.trackSid;
   if(typeof streamId!=='string'||!streamId||streamId.length>150||!Number.isSafeInteger(m.receiverGeneration)||m.receiverGeneration<1||!Number.isSafeInteger(m.sequence)||m.sequence<0||!Number.isSafeInteger(m.sampleTime)||m.sampleTime<0||!Number.isSafeInteger(m.sampleCount)||m.sampleCount<1||!Number.isInteger(m.sampleRate)||m.sampleRate<8000||m.sampleRate>192000||m.sampleCount>Math.ceil(m.sampleRate*.035)||!Number.isInteger(m.channels)||m.channels<1||m.channels>8||m.format!=='f32le'||!Number.isFinite(m.decodedMonotonicMs)||!(body instanceof Uint8Array)||body.length!==m.sampleCount*m.channels*4)return{accepted:false,reason:'invalid-decoded-frame'};
   if(states.get(a.sourceId+'\0'+a.epoch)!==s)return {accepted:false,reason:'owner-epoch-revoked'};
   if((s.trackSid&&s.trackSid!==streamId)||m.receiverGeneration<s.generation||directPcm&&m.captureGeneration<s.captureGeneration)return {accepted:false,reason:'stale-decoder-identity'};
   if(s.trackSid!==streamId||s.generation!==m.receiverGeneration||directPcm&&s.captureGeneration!==m.captureGeneration){s.trackSid=streamId;s.generation=m.receiverGeneration;s.captureGeneration=directPcm?m.captureGeneration:0;s.streamEpoch=randomUUID();s.last=null}
   if(s.last&&(m.sequence<=s.last.sequence||m.sampleTime<s.last.sampleEnd))return {accepted:false,reason:'duplicate-or-overlap'};
   const gap=s.last?m.sampleTime!==s.last.sampleEnd||m.sequence!==s.last.sequence+1:false;
   // Real discontinuity propagated by sample/sequence to existing assembler.
   s.last={sequence:m.sequence,sampleEnd:m.sampleTime+m.sampleCount};
   const accepted=send({type:'browser-fast-pcm',sourceId:m.sourceId,epoch:s.streamEpoch,originSourceEpoch:m.sourceEpoch,rtcEpoch:m.rtcEpoch,receiverGeneration:m.receiverGeneration,trackSid:directPcm?null:m.trackSid,captureStreamId:directPcm?m.captureStreamId:null,captureGeneration:directPcm?m.captureGeneration:null,clockBasis:directPcm?'browser-capture-sample-clock':'rtc-decoded-receiver',nativeClockVerified:false,transport:directPcm?'direct-webrtc-pcm':s.grant.transport==='direct-webrtc'?'direct-webrtc':'owner-sfu-webrtc',encryption:directPcm?'dtls-sctp-direct':s.grant.transport==='direct-webrtc'?'dtls-srtp-direct':'owner-livekit-e2ee',captureMonotonicMs:directPcm?m.captureMonotonicMs:null,receiverArrivalUtcMs:directPcm&&Number.isFinite(m.receiverArrivalUtcMs)?m.receiverArrivalUtcMs:null,
    captureToReceiverUpperMs:directPcm&&Number.isFinite(m.captureToReceiverUpperMs)?m.captureToReceiverUpperMs:null,captureToReceiverLowerMs:directPcm&&Number.isFinite(m.captureToReceiverLowerMs)?m.captureToReceiverLowerMs:null,clockUncertaintyMs:directPcm&&Number.isFinite(m.clockUncertaintyMs)?m.clockUncertaintyMs:null,latencyBasis:directPcm&&m.latencyBasis==='first-observable-capture-to-owner-browser'?m.latencyBasis:null,sequence:m.sequence,sampleTime:m.sampleTime,sampleCount:m.sampleCount,sampleRate:m.sampleRate,channels:m.channels,format:'f32le',receivedUtcMs:clock(),monotonicMs:m.decodedMonotonicMs,pcm:Buffer.from(body).toString('base64')});
   return {accepted:accepted===true,gap,sourceId:m.sourceId,sourceEpoch:m.sourceEpoch,epoch:m.rtcEpoch,sequence:m.sequence};
 }
 return {install,remove,offer};
}

