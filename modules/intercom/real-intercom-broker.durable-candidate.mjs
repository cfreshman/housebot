// Source-only adapter. This file has no issuer credentials or live routes.
import {createIntercomSessions} from './intercom-sessions.durable-candidate.mjs';
import {randomBytes} from 'node:crypto';
const prefix='/v1/housebot-guest/';
const routes=new Set(['real-intercom-challenge','real-intercom-execute','owner-real-intercom-list','owner-real-intercom-readiness','owner-real-intercom-decision','owner-real-intercom-grant','owner-real-intercom-display-grant','owner-real-intercom-end']);
const deny=(m='Intercom unavailable')=>{throw Object.assign(Error(m),{status:403})};
export const intercomCaps=[
 {op:'intercom.audio.request',resource:'home-intercom',label:'Request room audio call'},
 {op:'intercom.video.request',resource:'home-intercom',label:'Request call with optional guest video'}
];
export function createRealIntercomBroker({store,resolveOwner,origin,collect,send,issuer,onIncoming,onState,resolveDisplay=async()=>null,clock=Date.now}){
 const records=new Map(),owners=new Map(),subscriptions=new Map(),pageTickets=new Map(),readyOwners=new Map();
 let serial=Promise.resolve();const enqueue=f=>{const p=serial.then(f);serial=p.catch(()=>{});return p};
 const current=id=>store.d.prepare('SELECT * FROM guest WHERE id=?').get(id);
 const allowed=(g,op)=>g?.state==='accepted'&&['owner-test-home','owner-test-full-home'].includes(g.home)&&intercomCaps.some(c=>c.op===op)&&store.allows(g,op,'home-intercom');
 const owned=(id,owner)=>{const r=records.get(id);if(!r||r.owner!==owner)deny();return r};
 const authority=createIntercomSessions({...issuer,authorizeGuest:async(id,link)=>id===link&&[...records.values()].some(r=>r.grantId===id&&allowed(current(id),r.op)),authorizeResident:async id=>owners.has(id),onEvent:e=>onState?.(e)});
 const safeView=r=>({id:r.id,callerName:r.callerName,kind:r.op==='intercom.video.request'?'video':'audio',state:r.state,sessionId:r.sessionId??null,epoch:r.sessionId?authority.snapshot().find(s=>s.sessionId===r.sessionId)?.epoch??null:null});
 function reconcile(s){for(const r of records.values())if(r.sessionId===s.sessionId&&r.state==='accepted'){if(s.state==='closed'||!s.participants.some(p=>p.requestId===r.id))r.state='ended';else if(s.state==='close-unconfirmed')r.state='close-unconfirmed';}}
 async function endInvalid(id){const r=records.get(id);if(!r||!['requested','accepted'].includes(r.state))return;if(r.state==='requested'){await authority.reject({residentId:r.owner,requestId:r.id});r.state='declined';return}const s=authority.snapshot().find(x=>x.sessionId===r.sessionId),p=s?.participants.find(x=>x.requestId===r.id);if(p){const ended=await authority.leave({actorId:r.owner,sessionId:r.sessionId,participantId:p.participantId});reconcile(ended);r.state=ended.closeConfirmed?'ended':'close-unconfirmed'}}
 function endRevoked(id){return enqueue(()=>endInvalid(id))}
 function payload(g,m){
  if(m.action==='request'){
   const op=m.kind==='video'?'intercom.video.request':m.kind==='audio'?'intercom.audio.request':null;
   const callerName=g?.name??m.callerName;if(!op||!allowed(g,op)||typeof callerName!=='string'||!callerName.trim()||callerName.length>96||/[\u0000-\u001f\u007f]/.test(callerName))deny();
   return {action:'request',op,callerName:callerName.trim()};
  }
  if(!['status','grant','page','end'].includes(m.action)||typeof m.callId!=='string')deny();
  const r=records.get(m.callId);if(!r||r.grantId!==g?.id||!allowed(g,r.op))deny();
  return {action:m.action,callId:r.id};
 }
 async function guest(g,p){
  if(p.action==='request'){
   const old=[...records.values()].find(r=>r.grantId===g.id&&['requested','accepted'].includes(r.state));if(old)return safeView(old);
   // Authorization is recorded before request, since authority validates exact linked actor.
   const provisional={id:'pending:'+g.id,grantId:g.id,owner:g.owner,op:p.op,callerName:p.callerName,state:'requested'};records.set(provisional.id,provisional);
   owners.set(g.owner,true);
   let x;try{x=await authority.request({guestId:g.id,linkId:g.id,videoRequested:p.op==='intercom.video.request'})}finally{records.delete(provisional.id)}
   const r={...provisional,id:x.requestId};records.set(r.id,r);
   const unsubscribe=store.subscribeFixture(g.id,p.op,'home-intercom',()=>void endRevoked(r.id).catch(()=>{}));subscriptions.set(r.id,unsubscribe);
   // Caller label is device-signed and self-asserted, not verified identity.
   await onIncoming?.({owner:r.owner,...safeView(r)});
   return safeView(r);
  }
  const r=records.get(p.callId);
  if(p.action==='status')return safeView(r);
  if(p.action==='page'){if(r.state!=='accepted')deny('Resident has not accepted');const s=authority.snapshot().find(x=>x.sessionId===r.sessionId&&x.state==='active'),member=s?.participants.find(q=>q.requestId===r.id);if(!member)deny();for(const [k,v] of pageTickets)if(v.expires<=Date.now()||v.grantId===g.id)pageTickets.delete(k);if(pageTickets.size>=128)deny('Call page unavailable');const ticket=randomBytes(32).toString('base64url');pageTickets.set(ticket,{grantId:g.id,callId:r.id,sessionId:s.sessionId,epoch:s.epoch,camera:member.video===true,expires:Date.now()+30000});return {path:'/housebot/guest/call/',callId:r.id,pageTicketInternal:ticket}}
  if(p.action==='grant'){if(r.state!=='accepted')deny('Resident has not accepted');return authority.grant({actorId:g.id,sessionId:r.sessionId})}
  if(r.state==='requested'){await authority.reject({residentId:r.owner,requestId:r.id});r.state='ended'}
  else if(r.state==='accepted'){const s=await authority.leave({actorId:g.id,sessionId:r.sessionId});reconcile(s);r.state=s.closeConfirmed?'ended':'close-unconfirmed'}
  return safeView(r);
 }
 return {async handle(req,res,path){
  const route=path.startsWith(prefix)?path.slice(prefix.length):null;if(!routes.has(route))return false;
  try{
   if(req.method!=='POST'||req.headers.origin!==origin)deny('Origin refused');
   const m=JSON.parse((await collect(req,16384)).toString());let result;
   if(route==='real-intercom-challenge'){const g=current(m.grantId);result=store.challenge(g.id,'grant-intercom',payload(g,m))}
   else if(route==='real-intercom-execute'){
    // Existing GuestStore.take verifies the device JWK and one-use exact signed payload.
    const evidence=store.tx(()=>{const {c,payload:p}=store.take(m.challengeId,m.signature,'grant-intercom'),g=current(c.subject);if(!g||g.state!=='accepted'||!['owner-test-home','owner-test-full-home'].includes(g.home))deny();return {g,p}});
    result=await enqueue(async()=>{const g=current(evidence.g.id),p=evidence.p;if(p.action==='request'?!allowed(g,p.op):!allowed(g,records.get(p.callId)?.op)||records.get(p.callId)?.grantId!==g.id)deny();return guest(g,p)});
   }else{
    const owner=await resolveOwner(req,m);if(!owner)deny('Owner required');owners.set(owner,true);
    result=await enqueue(async()=>{
     if(route==='owner-real-intercom-readiness'){if(typeof m.ready!=='boolean')deny('Invalid readiness receipt');if(m.ready)readyOwners.set(owner,clock());else readyOwners.delete(owner);return {ready:m.ready}}
     if(route==='owner-real-intercom-list'){for(const r of records.values())if(r.owner===owner&&['requested','accepted'].includes(r.state)&&!allowed(current(r.grantId),r.op))await endInvalid(r.id);return [...records.values()].filter(r=>r.owner===owner).map(safeView)}
     const r=owned(m.callId,owner);
     if(route==='owner-real-intercom-decision'){
      if(r.state!=='requested'||!allowed(current(r.grantId),r.op))deny();
      if(m.decision==='reject'){await authority.reject({residentId:owner,requestId:r.id});r.state='declined'}
      else if(m.decision==='accept'){const s=await authority.accept({residentId:owner,requestId:r.id,allowGuestVideo:m.allowGuestVideo===true});r.state='accepted';r.sessionId=s.sessionId}
      else deny('Explicit decision required');return safeView(r);
     }
     if(r.state!=='accepted')deny('Call not accepted');
     if(route==='owner-real-intercom-display-grant'){const authorization=await resolveDisplay(owner,m.destinationId,r.sessionId);if(!authorization)deny('Selected display unavailable');return authority.displayGrant({residentId:owner,sessionId:r.sessionId,destinationId:m.destinationId,authorization})}
     if(route==='owner-real-intercom-grant'){
      // The owner can obtain host grant only while at least one eligible accepted participant remains.
      const active=[...records.values()].some(x=>x.owner===owner&&x.sessionId===r.sessionId&&x.state==='accepted'&&allowed(current(x.grantId),x.op));if(!active)deny();
      return authority.grant({actorId:owner,sessionId:r.sessionId});
     }
     const s=await authority.leave({actorId:owner,sessionId:r.sessionId});reconcile(s);return {state:s.state,closeConfirmed:s.closeConfirmed};
    });
   }
   const ticket=result?.pageTicketInternal;if(ticket)delete result.pageTicketInternal;send(res,200,JSON.stringify({ok:true,result}),{'Content-Type':'application/json','Cache-Control':'private, no-store','Referrer-Policy':'no-referrer',...(ticket?{'Set-Cookie':'__Host-hb-call-page='+ticket+'; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age=30'}:{})});
  }catch(e){send(res,e.status||400,JSON.stringify({ok:false,error:e.status?e.message:'Intercom unavailable'}),{'Content-Type':'application/json','Cache-Control':'private, no-store','Referrer-Policy':'no-referrer'})}
  return true;
 },readyCapabilities(owner){const t=readyOwners.get(owner);return Number.isFinite(t)&&clock()-t>=0&&clock()-t<6000?intercomCaps:[]},authorizePage(req){if(req.method!=='GET')return null;const token=(req.headers.cookie||'').split(';').map(x=>x.trim()).find(x=>x.startsWith('__Host-hb-call-page='))?.split('=')[1];if(!token)return null;const t=pageTickets.get(token);pageTickets.delete(token);if(!t||t.expires<=Date.now())return null;const r=records.get(t.callId),g=current(t.grantId),s=authority.snapshot().find(x=>x.sessionId===t.sessionId&&x.epoch===t.epoch&&x.state==='active');if(!r||r.state!=='accepted'||!allowed(g,r.op)||!s?.participants.some(p=>p.requestId===r.id))return null;return {callId:r.id,camera:t.camera,kind:r.op==='intercom.video.request'?'video':'audio'}},async close(){pageTickets.clear();readyOwners.clear();for(const s of authority.snapshot())if(s.state==='active')try{const out=await authority.leave({actorId:s.residentId,sessionId:s.sessionId});reconcile(out)}catch{};for(const f of subscriptions.values())f();subscriptions.clear();return authority.snapshot()}};
}
