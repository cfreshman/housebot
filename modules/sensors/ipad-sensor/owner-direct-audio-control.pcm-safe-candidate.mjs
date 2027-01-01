import{randomUUID}from'node:crypto';import{sourceProof}from'./paired_audio_source_contract.mjs';
// A lease is checked against both a process monotonic timer and an independent
// UTC deadline at the receiving processes. Leave a clock margin below their
// existing 1500 ms maximum, exactly as in the direct peer fixture. Never extend
// authority or accept a grant exceeding the original ceiling.
const leaseMs=1400;
const op='microphone.live.owner';export const DIRECT_AUDIO_TYPES=new Set(['audio-direct-open','audio-direct-lease','audio-direct-stop']);
const validSdp=(x,type)=>x?.type===type&&typeof x.sdp==='string'&&x.sdp.length<=65536&&/^m=application\s+\d+\s+UDP\/DTLS\/SCTP\s+webrtc-datachannel\s*$/gm.test(x.sdp)&&(x.sdp.match(/^m=/gm)||[]).length===1;
export function createOwnerDirectAudioControl({lookup,configured,receiver,clock=Date.now,monotonic=()=>performance.now()}){
 let shuttingDown=false;const active=new Map(),pending=new Set(),key=(v,s)=>JSON.stringify([v,s]),deny=()=>{throw Object.assign(Error('Direct owner microphone unavailable'),{authorityDenied:true})};
 async function proof(v,m){const r=await lookup(v,m.sourceId);return await configured(v,m.sourceId)===true&&sourceProof({viewerId:v,sourceId:m.sourceId,sourceEpoch:m.sourceEpoch,registry:r,now:clock()})}
 async function close(a){if(!a||a.closed)return false;a.closed=true;clearInterval(a.timer);clearTimeout(a.deadlineTimer);active.delete(key(a.viewerId,a.sourceId));if(a.handle)await receiver.close(a.handle);return true}
 async function renew(a){if(!a||a.closed||a.renewing)deny();a.renewing=true;try{if(!await proof(a.viewerId,a)||a.closed){await close(a);deny()}const expiry=clock()+leaseMs;a.deadline=monotonic()+leaseMs;clearTimeout(a.deadlineTimer);a.deadlineTimer=setTimeout(()=>void close(a).catch(()=>{}),leaseMs);const r={allowed:true,sourceId:a.sourceId,sourceEpoch:a.sourceEpoch,epoch:a.epoch,validForMs:leaseMs,validUntilUtcMs:expiry};try{await receiver.lease(a.handle,r)}catch{await close(a);deny()}if(a.closed)deny();return{...r,validForMs:Math.max(0,Math.floor(a.deadline-monotonic()))}}finally{a.renewing=false}}
 async function execute(viewerId,m,body){if(shuttingDown||!DIRECT_AUDIO_TYPES.has(m?.type)||body?.byteLength!==0||m.op!==op||m.viewerId!==undefined||m.ownerId!==undefined)deny();const k=key(viewerId,m.sourceId);let a=active.get(k);
 if(m.type==='audio-direct-stop'){if(!a||a.sourceEpoch!==m.sourceEpoch||a.epoch!==m.epoch)deny();await close(a);return{ok:true,closed:true}}
 if(m.type==='audio-direct-lease'){if(!a||a.sourceEpoch!==m.sourceEpoch||a.epoch!==m.epoch||a.closed||!await proof(viewerId,m)||monotonic()>=a.deadline){if(a&&a.epoch===m.epoch)await close(a);deny()}return{ok:true,allowed:true,sourceId:a.sourceId,sourceEpoch:a.sourceEpoch,epoch:a.epoch,validForMs:Math.max(0,Math.floor(a.deadline-monotonic()))}}
 if(!validSdp(m.offer,'offer')||m.epoch!==undefined||pending.has(k)||!await proof(viewerId,m)||shuttingDown)deny();pending.add(k);
 try{if(a)await close(a);a={viewerId,sourceId:m.sourceId,sourceEpoch:m.sourceEpoch,epoch:randomUUID(),closed:false,handle:null};active.set(k,a);const grant={op,sourceId:a.sourceId,sourceEpoch:a.sourceEpoch,epoch:a.epoch,transport:'direct-webrtc-pcm',publisherIdentity:'paired-mic-'+randomUUID(),receiverOnly:true,e2eeRequired:true,audio:true,video:false,expiresAt:clock()+10000};try{a.handle=await receiver.open(grant,{offer:m.offer});if(a.closed&&a.handle){await receiver.close(a.handle);deny()}if(!a.handle||!await proof(viewerId,m))deny();await renew(a);a.timer=setInterval(()=>{if(!a.renewing&&!a.closed)void renew(a).catch(()=>close(a).catch(()=>{}))},350);const answer=await receiver.answer(a.handle);if(a.closed||!validSdp(answer,'answer')||!await proof(viewerId,m))deny();return{ok:true,type:'audio-direct-grant',op,sourceId:a.sourceId,sourceEpoch:a.sourceEpoch,epoch:a.epoch,answer,validForMs:Math.max(0,Math.floor(a.deadline-monotonic())),transport:'direct-webrtc-pcm'}}catch(e){await close(a);throw e}}finally{pending.delete(k)}
 }
 return{execute,async close(){shuttingDown=true;await Promise.allSettled([...active.values()].map(close))}}
}


