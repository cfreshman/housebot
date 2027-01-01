import{randomUUID}from'node:crypto';
const op='kiosk.data.owner';export const DIRECT_KIOSK_TYPES=new Set(['data-direct-open','data-direct-lease','data-direct-stop']);
const validSdp=(x,type)=>x?.type===type&&typeof x.sdp==='string'&&x.sdp.length<=65536&&/^m=application\s+\d+\s+UDP\/DTLS\/SCTP\s+webrtc-datachannel\s*$/gm.test(x.sdp)&&(x.sdp.match(/^m=/gm)||[]).length===1;
export function createOwnerDirectKioskControl({authorizeDisplay,fanout,peer,clock=Date.now,monotonic=()=>performance.now()}){
 let shuttingDown=false;const active=new Map(),pending=new Set(),key=(v,s)=>JSON.stringify([v,s]),deny=()=>{throw Object.assign(Error('Paired direct display unavailable'),{authorityDenied:true})};
 async function proof(v,s){return typeof v==='string'&&typeof s==='string'&&await authorizeDisplay(v,s)===true}
 async function close(a){if(!a||a.closed)return;a.closed=true;active.delete(a.key);clearInterval(a.timer);clearTimeout(a.deadlineTimer);a.sub?.close();if(a.handle)await peer.close(a.handle)}
 async function renew(a){if(a.closed||a.renewing)deny();a.renewing=true;try{if(!await proof(a.viewerId,a.sourceId)||a.closed){await close(a);deny()}a.deadline=monotonic()+1500;clearTimeout(a.deadlineTimer);a.deadlineTimer=setTimeout(()=>void close(a).catch(()=>{}),1500);const x={allowed:true,sourceId:a.sourceId,epoch:a.epoch,validForMs:1500,validUntilUtcMs:clock()+1500};try{await peer.lease(a.handle,x)}catch{await close(a);deny()}return{...x,validForMs:Math.max(0,Math.floor(a.deadline-monotonic()))}}finally{a.renewing=false}}
 async function execute(viewerId,m,body){if(shuttingDown||!DIRECT_KIOSK_TYPES.has(m?.type)||m.op!==op||m.viewerId!==undefined||m.ownerId!==undefined||body?.byteLength!==0)deny();const k=key(viewerId,m.sourceId);let a=active.get(k);
 if(m.type!=='data-direct-open'){if(!a||a.epoch!==m.epoch||a.closed)deny();if(m.type==='data-direct-stop'){await close(a);return{ok:true,closed:true}}if(!await proof(viewerId,m.sourceId)||monotonic()>=a.deadline){await close(a);deny()}return{ok:true,allowed:true,sourceId:a.sourceId,epoch:a.epoch,validForMs:Math.max(0,Math.floor(a.deadline-monotonic()))}}
 if(m.epoch!==undefined||!validSdp(m.offer,'offer')||pending.has(k)||!await proof(viewerId,m.sourceId)||shuttingDown)deny();pending.add(k);
 try{if(a)await close(a);a={key:k,viewerId,sourceId:m.sourceId,epoch:randomUUID(),closed:false,handle:null,sub:null};active.set(k,a);const grant={op,sourceId:a.sourceId,epoch:a.epoch,transport:'direct-webrtc-kiosk-data',receiverOnly:true,e2eeRequired:true,audio:false,video:false,expiresAt:clock()+10000};
 try{a.handle=await peer.open(grant,{offer:m.offer});if(a.closed&&a.handle){await peer.close(a.handle);deny()}if(!a.handle||!await proof(viewerId,a.sourceId))deny();await renew(a);a.timer=setInterval(()=>{if(!a.renewing&&!a.closed)void renew(a).catch(()=>close(a).catch(()=>{}))},350);const answer=await peer.answer(a.handle);if(a.closed||!validSdp(answer,'answer')||!await proof(viewerId,a.sourceId))deny();
 // Fanout already emits only approved numeric/presentation packets. Controller
 // forwards latest-only for this exact peer and never queues stale frames.
 a.sub=await fanout.subscribeDirect({viewerId,sourceId:a.sourceId,send:packet=>{if(a.closed||monotonic()>=a.deadline)return;try{Promise.resolve(peer.send(a.handle,packet)).catch(()=>close(a).catch(()=>{}))}catch{void close(a).catch(()=>{})}}});if(a.closed){a.sub.close();deny()}return{ok:true,type:'data-direct-grant',op,sourceId:a.sourceId,epoch:a.epoch,answer,validForMs:Math.max(0,Math.floor(a.deadline-monotonic())),transport:grant.transport}}catch(e){await close(a);throw e}
 }finally{pending.delete(k)}
 }
 return{execute,async close(){shuttingDown=true;await Promise.allSettled([...active.values()].map(close))}}
}

