import {randomUUID} from 'node:crypto';
import {createGuestVideoLeaseQuery} from './guest-video-lease-query.candidate.mjs';
const deny=(m='Not available')=>{throw Object.assign(Error(m),{status:403})};
const READ_OPS=new Set(['map.live.read','camera.live.read','kiosk.live.read']);
const RESOURCE=/^[a-zA-Z0-9._:-]{1,128}$/;
function verifiedReadCapabilities(capabilities){if(!Array.isArray(capabilities)||!capabilities.length||capabilities.length>64)deny('Real read capability registry unavailable');const out=capabilities.map(c=>{if(!c||!READ_OPS.has(c.op)||!RESOURCE.test(c.resource)||typeof c.label!=='string'||!c.label.trim()||c.label.length>120)deny('Invalid real read capability registry');return Object.freeze({op:c.op,resource:c.resource,label:c.label})});if(new Set(out.map(c=>c.op+'|'+c.resource)).size!==out.length)deny('Duplicate real read capability');return Object.freeze(out)}
export function validateRead(input,realCaps){
 const {op,resource,action,streamId,recipientKey,variant,key,offset,version,layer}=input;
 if(!realCaps.some(c=>c.op===op&&c.resource===resource))deny('Read scope refused');
 if(op==='map.live.read'?!['map','asset-manifest','asset-chunk'].includes(action):op==='kiosk.live.read'?!['open','pull','close','livekit-open','livekit-close','livekit-support'].includes(action):!['snapshot','open','pull','close','livekit-open','livekit-close','livekit-support'].includes(action))deny('Read action refused');if(action==='asset-manifest'&&!['hybrid','hybrid-preview'].includes(variant))deny('Only hybrid room asset granted');if(action==='asset-chunk'&&(!(/^(coarse|medium|full)\.(splat|mesh|orientation)$/.test(key||'')||key==='preview.points')||!Number.isSafeInteger(offset)||offset<0||offset%(key==='preview.points'?65536:1400000)!==0||typeof version!=='string'||!/^\d+-\d+(?:\.\d+)?$/.test(version)))deny('Invalid room asset range');
 if(['livekit-open','livekit-close'].includes(action)&&!['full','thumbnail'].includes(layer))deny('Video layer refused');
 if(['pull','close','livekit-close'].includes(action)?typeof streamId!=='string'||!/^[a-f0-9-]{36}$/.test(streamId):streamId!=null)deny('Bad stream identity');
 if(!recipientKey||recipientKey.kty!=='EC'||recipientKey.crv!=='P-256'||recipientKey.d!==undefined||!['x','y'].every(k=>typeof recipientKey[k]==='string'&&/^[A-Za-z0-9_-]{43}$/.test(recipientKey[k])))deny('Bad encryption key');
 return {op,resource,action,streamId:streamId??null,...(["livekit-open","livekit-close"].includes(action)?{layer}:{}),...(action==='asset-manifest'?{variant}:action==='asset-chunk'?{key,offset,version}:{}),recipientKey:{kty:'EC',crv:'P-256',x:recipientKey.x,y:recipientKey.y}}
}
export function createRealBroker({store,resolveOwner,origin,originForRequest=()=>origin,collect,send,capabilities,catalog=null,videoIssuer=null,now=Date.now}){
 const baseline=verifiedReadCapabilities(capabilities),realCaps=owner=>catalog?catalog.capabilities(owner):baseline,registered=(owner,op,resource)=>realCaps(owner).some(c=>c.op===op&&c.resource===resource);
 const pending=new Map(),waiters=new Map(),receipts=new Map();
 function prune(){let bytes=0;for(const [id,r] of receipts){if(r.done&&r.expires<=now())receipts.delete(id);else bytes+=r.bytes||0}for(const [id,r] of receipts){if(receipts.size<=16&&bytes<=12000000)break;if(r.done){receipts.delete(id);bytes-=r.bytes||0}}}
 const safe=(g,op,resource)=>store.activeGrant(g)&&['owner-test-home','owner-test-full-home'].includes(g.home)&&registered(g.owner,op,resource)&&store.allows(g,op,resource);
 const windowMatches=(g,r)=>r.scopeWindow===undefined||store.readWindow(g)===r.scopeWindow;
 const allowedRead=(g,r)=>safe(g,r.op,r.resource)&&windowMatches(g,r)&&(!['asset-manifest','asset-chunk'].includes(r.action)||g.home==='owner-test-full-home')&&(!['livekit-open','livekit-close','livekit-support'].includes(r.action)||!!videoIssuer)&&(r.action!=='livekit-open'||videoIssuer.supports(r.op,r.resource,r.layer,g.owner))&& (r.action!=='livekit-close'||videoIssuer.admitted({owner:g.owner,grantId:g.id,op:r.op,resource:r.resource,layer:r.layer,epoch:r.streamId}));
  const current=id=>store.getGrant(id);
 const ownerPrincipals=videoIssuer?.ownerPrincipals;
 const viewerId=x=>x===null||typeof x==='string'&&/^[a-f0-9-]{36}$/i.test(x);
 const ownerReadAllowed=(p,r)=>!!p&&p.principalKind==='owner-app'&&registered(p.owner,r.op,r.resource)&&ownerPrincipals?.allows(p,r.op,r.resource)&&['camera.live.read','kiosk.live.read'].includes(r.op)&&(!['livekit-open','livekit-close','livekit-support'].includes(r.action)||!!videoIssuer)&&(r.action!=='livekit-open'||videoIssuer.supports(r.op,r.resource,r.layer,p.owner))&&(r.action!=='livekit-close'||videoIssuer.admitted({owner:p.owner,grantId:p.id,op:r.op,resource:r.resource,layer:r.layer,epoch:r.streamId}));
 const allowedJobRead=j=>j.principalKind==='owner-app'?ownerReadAllowed(ownerPrincipals?.get(j.grantId),j):allowedRead(current(j.grantId),j);
 const videoLease=createGuestVideoLeaseQuery({list:async owner=>{store.sweepExpired();return [...store.listReadGrants(owner).filter(g=>['owner-test-home','owner-test-full-home'].includes(g.home)),...(ownerPrincipals?.list(owner)??[])]},allows:(g,op,r)=>g.principalKind==='owner-app'?ownerPrincipals.allows(g,op,r):store.allows(g,op,r),activeGrant:g=>g.principalKind==='owner-app'?!!ownerPrincipals.get(g.id):store.activeGrant(g),registered:(op,r,owner)=>registered(owner,op,r),clock:now});
 function finish(id,value,error=null){const j=pending.get(id);if(!j)return;pending.delete(id);clearTimeout(j.timer);error?j.reject(error):j.resolve(value)}
 function enqueue(g,read,challengeId,ownerApp=false){
  if(pending.size>=12)throw Object.assign(Error('Read relay busy'),{status:503});
  return new Promise((resolve,reject)=>{const id=randomUUID(),job={id,owner:g.owner,grantId:g.id,challengeId,...read,...(ownerApp?{principalKind:'owner-app'}:{}),fullRoom:ownerApp||g.home==='owner-test-full-home',allowedCameraIds:(ownerApp?realCaps(g.owner):JSON.parse(g.caps)).filter(c=>c.op==='camera.live.read').map(c=>c.resource),expires:now()+9000,claimed:false,resolve,reject};job.timer=setTimeout(()=>finish(id,null,Object.assign(Error('Read relay timed out'),{status:503})),9000);pending.set(id,job);waiters.get(g.owner)?.()})
 }
 function active(owner){store.sweepExpired();return [...store.listReadGrants(owner).filter(g=>['owner-test-home','owner-test-full-home'].includes(g.home)&&store.activeGrant(g)&&store.readWindow(g)!==null).map(x=>x.id),...(ownerPrincipals?.list(owner)??[]).map(p=>p.id)]}
 function jobs(owner){const out=[];for(const j of pending.values()){if(j.owner!==owner||j.claimed)continue;if(!allowedJobRead(j)){finish(j.id,null,Object.assign(Error('Grant unavailable'),{status:403}));continue}j.claimed=true;const {timer,resolve,reject,claimed,...data}=j;out.push(data);if(out.length===2)break}return out}
 async function poll(owner){let list=jobs(owner);if(!list.length)await new Promise(resolve=>{const old=waiters.get(owner);if(old)old();const done=()=>{clearTimeout(timer);if(waiters.get(owner)===done)waiters.delete(owner);resolve()};const timer=setTimeout(done,3500);waiters.set(owner,done)});return {jobs:list.length?list:jobs(owner),activeRealGrantIds:active(owner)}}
 function verifyEnvelope(e){if(!e||!e.publicKey||e.publicKey.kty!=='EC'||e.publicKey.crv!=='P-256'||e.publicKey.d!==undefined||!['x','y'].every(k=>typeof e.publicKey[k]==='string'&&/^[A-Za-z0-9_-]{43}$/.test(e.publicKey[k]))||typeof e.iv!=='string'||!/^[A-Za-z0-9_-]{16}$/.test(e.iv)||typeof e.ciphertext!=='string'||e.ciphertext.length>3800000||!/^[A-Za-z0-9_-]+$/.test(e.ciphertext))deny('Invalid encrypted receipt');return {publicKey:{kty:'EC',crv:'P-256',x:e.publicKey.x,y:e.publicKey.y},iv:e.iv,ciphertext:e.ciphertext}}
 const stopReadInvalidation=store.onReadScopeInvalidated?.(grantId=>{for(const [id,j] of pending)if(j.grantId===grantId)finish(id,null,Object.assign(Error('Call read window ended'),{status:403}));for(const [id,r] of receipts)if(r.grantId===grantId)receipts.delete(id);const g=current(grantId);if(g)waiters.get(g.owner)?.()});
 const stopOwnerInvalidation=ownerPrincipals?.onInvalidated(id=>{for(const [jobId,j] of pending)if(j.principalKind==='owner-app'&&j.grantId===id)finish(jobId,null,Object.assign(Error('Owner viewer unavailable'),{status:403}))});
 return {canObserve(g){return !!g&&realCaps(g.owner).some(c=>safe(g,c.op,c.resource))},async handle(req,res,path){
  const route=path.slice('/v1/housebot-guest/'.length);if(!path.startsWith('/v1/housebot-guest/')||!['real-read-challenge','real-read','owner-read-poll','owner-read-complete','owner-app-read-capabilities','owner-app-real-read','owner-app-read-revoke','owner-read-video-lease','owner-video-epoch-open','owner-video-epoch-grant','owner-video-epoch-release','owner-video-epoch-close'].includes(route))return false;
  try{
   if(req.method!=='POST'||req.headers.origin!==originForRequest(req))deny('Origin refused');
   const m=JSON.parse((await collect(req,route==='owner-read-complete'?4000000:16384)).toString());let result;
   if(route==='real-read-challenge'){
    const g=current(m.grantId),read=validateRead(m,realCaps(g?.owner));if(!allowedRead(g,read))deny('Grant unavailable');
    result=store.challenge(g.id,'real-read',{...read,scopeWindow:store.readWindow(g)})
   }else if(route==='real-read'){
    prune();let entry=receipts.get(m.challengeId);
    if(entry){if(entry.signature!==m.signature||!allowedRead(current(entry.grantId),entry))deny('Grant unavailable')}
    else{const {g,read}=store.tx(()=>{const {c,payload}=store.take(m.challengeId,m.signature,'real-read'),g=current(c.subject),read={...validateRead(payload,realCaps(g?.owner)),scopeWindow:payload.scopeWindow};if(!allowedRead(g,read))deny('Grant unavailable');return {g,read}});entry={signature:m.signature,grantId:g.id,op:read.op,resource:read.resource,action:read.action,layer:read.layer,streamId:read.streamId,scopeWindow:read.scopeWindow,promise:enqueue(g,read,m.challengeId),expires:now()+15000,done:false,bytes:0};receipts.set(m.challengeId,entry);entry.promise.then(v=>{entry.done=true;entry.bytes=v.envelope.ciphertext.length;prune()},()=>{entry.done=true;prune()})}
    result=await entry.promise;if(!safe(current(entry.grantId),entry.op,entry.resource)||!windowMatches(current(entry.grantId),entry))deny('Grant unavailable')
   }else{
    const owner=await resolveOwner(req,m);if(!owner)deny('Owner required');
        if(route==='owner-app-read-capabilities'){if(!viewerId(m.viewerId)||Object.keys(m).some(k=>!['device','viewerId'].includes(k)))deny('Exact paired owner viewer required');result={capabilities:realCaps(owner)}}
    else if(route==='owner-app-read-revoke'){if(!ownerPrincipals||!viewerId(m.viewerId)||Object.keys(m).some(k=>!['device','viewerId'].includes(k)))deny('Exact paired owner viewer required');result=await ownerPrincipals.revoke(owner,m.viewerId)}
    else if(route==='owner-app-real-read'){
     if(!ownerPrincipals||!viewerId(m.viewerId)||Object.keys(m).some(k=>!['device','viewerId','op','resource','action','streamId','recipientKey','layer'].includes(k)))deny('Exact paired owner viewer required');
     const read=validateRead(m,realCaps(owner));if(!['camera.live.read','kiosk.live.read'].includes(read.op))deny('Owner camera read required');
     const binding={owner,viewerId:m.viewerId,op:read.op,resource:read.resource},closing=['livekit-close','close'].includes(read.action);
     if(read.action==='livekit-open'&&!videoIssuer.supports(read.op,read.resource,read.layer,owner))deny('Video source unavailable');
     const principal=closing?ownerPrincipals.find(binding):ownerPrincipals.touch(binding);if(!ownerReadAllowed(principal,read))deny('Owner viewer unavailable');
     const challengeId=randomUUID(),value=await enqueue(principal,read,challengeId,true);
     if(!ownerReadAllowed(ownerPrincipals.get(principal.id),read))deny('Owner viewer unavailable');result={challengeId,...value};
    }
    else if(route==='owner-read-poll'){if(Object.keys(m).some(k=>!['device','registeredCameras','presentationTheme'].includes(k)))deny('Exact owner poll required');if(Object.hasOwn(m,'presentationTheme')){if(!catalog)deny('Presentation unavailable');catalog.replaceTheme(owner,m.presentationTheme)}if(Object.hasOwn(m,'registeredCameras')){if(!catalog)deny('Camera catalog unavailable');catalog.replace(owner,m.registeredCameras)}result=await poll(owner)}
    else if(route==='owner-read-video-lease'){if(!videoIssuer||!videoIssuer.supports(m.op,m.resource,m.layer,owner,m.sourceEpoch)||Object.keys(m).some(k=>!['device','op','resource','epoch','layer','sourceEpoch'].includes(k)))deny('Video lease unavailable');result=await videoLease({ownerId:owner,op:m.op,resource:m.resource});if(m.epoch!==undefined){if(!['full','thumbnail'].includes(m.layer)||typeof m.sourceEpoch!=='string')deny('Exact epoch lease required');const binding={owner,op:m.op,resource:m.resource,layer:m.layer,epoch:m.epoch,sourceEpoch:m.sourceEpoch},epochActive=videoIssuer.state(binding),holders=new Set(epochActive?videoIssuer.viewerGrantIds(binding):[]);result={...result,capabilities:result.capabilities.filter(c=>holders.has(c.grantId)),epoch:m.epoch,layer:m.layer,sourceEpoch:m.sourceEpoch,epochActive}}}
    else if(route.startsWith('owner-video-epoch-')){if(!videoIssuer)deny('Video issuer unavailable');if(route==='owner-video-epoch-close')result=await videoIssuer.close({owner,input:m});else{const j=pending.get(m.jobId);if(!j||!j.claimed||j.owner!==owner||!allowedJobRead(j))deny('Exact claimed read job required');if(route==='owner-video-epoch-open')result=await videoIssuer.open({owner,job:j,input:m});else if(route==='owner-video-epoch-grant')result=await videoIssuer.grant({owner,job:j,input:m});else if(route==='owner-video-epoch-release')result=await videoIssuer.release({owner,job:j,input:m});else deny()}}
    else{const j=pending.get(m.jobId);if(!j||!j.claimed||j.owner!==owner)deny('Read job unavailable');if(j.principalKind==='owner-app'?!ownerReadAllowed(ownerPrincipals?.get(j.grantId),j):!safe(current(j.grantId),j.op,j.resource)||!windowMatches(current(j.grantId),j)){finish(j.id,null,Object.assign(Error('Grant unavailable'),{status:403}));deny('Grant unavailable')}
     if(m.unavailable===true)finish(j.id,null,Object.assign(Error('Current source unavailable'),{status:503}));else{if(j.action==='livekit-open'&&!videoIssuer?.hasJobAdmission(j.id,j))deny('Exact video admission not issued');finish(j.id,{envelope:verifyEnvelope(m.envelope)})};result={ok:true}
    }
   }
   send(res,200,JSON.stringify({ok:true,result}),{'Content-Type':'application/json','Referrer-Policy':'no-referrer'});
  }catch(e){send(res,e.status||400,JSON.stringify({ok:false,error:e.status?e.message:'Invalid request'}),{'Content-Type':'application/json','Referrer-Policy':'no-referrer'})}
  return true
 },close(){stopReadInvalidation?.();stopOwnerInvalidation?.();for(const j of [...pending.values()])finish(j.id,null,Error('Relay stopped'));for(const f of waiters.values())f();waiters.clear();receipts.clear()}}
}


