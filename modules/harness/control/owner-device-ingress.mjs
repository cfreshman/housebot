// Candidate: first-class authenticated owner requests in the incumbent receiver.
// This module never opens a database or creates a conversation. The incumbent
// receiver must provide its own transaction and canonical message/job store.
import {createHash} from 'node:crypto'
const uuid=s=>typeof s==='string'&&/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(s)
const err=(message,status)=>{throw Object.assign(Error(message),{status})}
const hash=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex')
export function ownerDeviceIngress({homeId,authorize,receiver,clock=Date.now}){
 if(typeof homeId!=='string'||!homeId||typeof authorize!=='function'||!['transaction','lookupRequest','lookupMessage','resolveTarget','admitOwnerMessage','lookupDelivery'].every(k=>typeof receiver?.[k]==='function'))throw Error('Incumbent receiver account authority is unavailable.')
 const base=ctx=>ctx?.homeId===homeId&&typeof ctx.ownerId==='string'&&ctx.ownerId&&ctx.role==='owner'&&ctx.scope==='harness.workspace'&&ctx.principal?.kind==='paired-owner-device'&&ctx.principal.deviceId===ctx.ownerId&&ctx.active?.()===true
 async function check(ctx){if(!base(ctx)||!await authorize(ctx)||!base(ctx))err('Owner workspace unavailable.',403)}
 function payload(input){
  // Browser chooses content, stable request ID, exact recipient, and reply.
  // It supplies no author, device, job, permission, status, or receipt.
  if(!input||Object.keys(input).some(k=>!['id','body','target','reply'].includes(k))||!uuid(input.id)||typeof input.body!=='string'||!input.body.trim()||input.body.length>8000||typeof input.target!=='string'||!input.target||input.target.length>160||input.reply!=null&&!uuid(input.reply))err('Invalid owner message.',400)
  return {id:input.id,body:input.body,target:input.target,reply:input.reply??null}
 }
 const receipt=(r,expected)=>{
  if(!r||r.homeId!==homeId||r.ownerId!==expected.ownerId||r.requestId!==expected.requestId||r.fingerprint!==expected.fingerprint||r.messageId!==expected.requestId||!uuid(r.jobId)||!Number.isSafeInteger(r.acceptedAt))err('Incumbent receipt unavailable.',503)
  return {id:r.messageId,jobId:r.jobId,acceptedAt:r.acceptedAt,stage:'accepted',source:'paired-owner-device'}
 }
 async function submit(input,ctx){
  const m=payload(input);await check(ctx)
  const prepared=await receiver.prepareTarget?.(homeId,m.target,ctx);const parent=m.reply?await receiver.prepareReply?.(homeId,m.reply,ctx):null;const prior=await receiver.prepareContext?.(homeId,m,ctx)||[];await check(ctx)
  // The incumbent transaction must atomically preserve the canonical message,
  // ordinary admitted job and request receipt. No network I/O or external side
  // effects are performed here. The existing dispatcher owns execution.
  const expected={homeId,ownerId:ctx.ownerId,requestId:m.id,fingerprint:hash([homeId,ctx.ownerId,m.id,m.body,m.target,m.reply])}
  const r=receiver.transaction(()=>{
   if(!base(ctx))err('Owner workspace unavailable.',403)
   const prior=receiver.lookupRequest(homeId,ctx.ownerId,m.id)
   if(prior){if(prior.fingerprint!==expected.fingerprint)err('Message identity conflict.',409);return receipt(prior,expected)}
   if(receiver.lookupMessage(homeId,m.id))err('Message identity conflict.',409)
   if(m.reply){const p=receiver.lookupMessage(homeId,m.reply)||parent;if(!p||p.homeId!==homeId||p.id!==m.reply||p.visible!==true)err('Reply unavailable.',404)}
   const target=receiver.resolveTarget(homeId,m.target,ctx,prepared)
   if(!target||target.key!==m.target||target.available!==true)err('Recipient unavailable.',409)
   if(!base(ctx))err('Owner workspace unavailable.',403)
   // The receiver implementation must use the same ordinary admission and
   // job policy as existing messages, adapted to a distinct owner actor.
   const accepted=receiver.admitOwnerMessage({message:{id:m.id,body:m.body,reply:m.reply,target:m.target,homeId,author:{kind:'paired-owner-device',id:ctx.ownerId},at:clock()},request:expected,target,context:ctx,parent,prior})
   if(!base(ctx))err('Owner workspace unavailable.',403)
   return receipt(accepted,expected)
  })
  await check(ctx) // no receipt returned after access is revoked
  return r
 }
 async function delivery(requestId,ctx){
  if(!uuid(requestId))err('Invalid message ID.',400)
  await check(ctx)
  const prior=receiver.lookupRequest(homeId,ctx.ownerId,requestId)
  if(!prior)err('Message unavailable.',404)
  const accepted=receipt(prior,{ownerId:ctx.ownerId,requestId,fingerprint:prior.fingerprint})
  const children=receiver.lookupChildren?.(homeId,prior.jobId,prior.messageId)||[],parent=receiver.lookupJob?.(homeId,prior.jobId,prior.messageId)
  if(children.length||parent?.recipients?.length){
   const responses=[]
   for(const child of children){const d=child.delivery;if(!d)continue;if(d.homeId!==homeId||d.jobId!==child.id||d.messageId!==prior.messageId||!uuid(d.responseId))err('Delivery receipt unavailable.',503);const response=receiver.lookupMessage(homeId,d.responseId);if(!response||response.reply!==prior.messageId||!response.visible)err('Delivery receipt unavailable.',503);responses.push({jobId:child.id,target:child.target,responseId:d.responseId,deliveredAt:d.deliveredAt,response})}
   await check(ctx)
   const attempts=parent?.recipients?.length?parent.recipients.map(p=>{const c=children.find(x=>x.id===p.job);return c?{id:c.id,status:c.status,target:c.target}:{id:p.job??null,status:p.status,target:p.key}}):children.map(({id,status,target})=>({id,status,target}))
   const terminal=attempts.length>0&&attempts.every(c=>['answered','completed','failed','cancelled'].includes(c.status)),failures=attempts.filter(c=>['failed','cancelled'].includes(c.status)).length
   const complete=terminal&&responses.length+failures>=attempts.length
   return {...accepted,stage:complete?(failures?(responses.length?'partial':'failed'):'delivered'):'accepted',responses,recipients:attempts}
  }
  const d=receiver.lookupDelivery(homeId,prior.jobId,prior.messageId)
  await check(ctx)
  if(!d){const job=receiver.lookupJob?.(homeId,prior.jobId,prior.messageId);return {...accepted,...(job?{jobStatus:job.status,jobStage:job.stage,...(['failed','cancelled'].includes(job.status)?{stage:job.status}:{})}:{})}}
  if(d.homeId!==homeId||d.jobId!==prior.jobId||d.messageId!==prior.messageId||!uuid(d.responseId)||!Number.isSafeInteger(d.deliveredAt))err('Delivery receipt unavailable.',503)
  const response=receiver.lookupMessage(homeId,d.responseId)
  if(!response||response.id!==d.responseId||response.homeId!==homeId||response.reply!==prior.messageId||response.visible!==true)err('Delivery receipt unavailable.',503)
  return {...accepted,stage:'delivered',responseId:d.responseId,deliveredAt:d.deliveredAt,response}
 }
 async function history(args,ctx){
  await check(ctx)
  const before=typeof args?.before==='object'&&args.before!==null?args.before.owner:undefined,limit=args?.limit??40
  if((before!==undefined&&before!==null&&!uuid(before))||!Number.isInteger(limit)||limit<1||limit>40)err('Invalid owner history cursor.',400)
  if(typeof receiver.history!=='function')err('Owner history unavailable.',503)
  const result=before===null?{messages:[],before:null}:receiver.history(homeId,{before,limit})
  await check(ctx);return result
 }
 return {submit,delivery,history}
}


