import {createHash} from 'node:crypto'
// The displayed value is a public identifier only. Its random opening stays
// off the QR and is bound to one sensor public key and one expiry.
export function sensorEnrollment({owner,now,grantSensor,profiles,authorize,alreadyGranted}){
 const pending=new Map()
 const validId=s=>typeof s==='string'&&/^[A-Za-z0-9_-]{43}$/.test(s)
 function present(x){return x&&x.owner===owner()&&x.expiresAt>now()&&!x.used}
 function start(input,desk){
  const {pk,nonce,expiresAt}=input
  if(!owner()||input.type!=='pair'||!profiles.has(input.scope)||input.flow!=='display-v1'||!validId(nonce)||typeof pk!=='string'||!/^B[\w-]{86}$/.test(pk)||!Number.isSafeInteger(expiresAt)||expiresAt<=now()||expiresAt>now()+120000)return null
  const id=createHash('sha256').update([pk,nonce,expiresAt].join('\n')).digest('base64url')
  let x=pending.get(id)
  if(!x){
   x={id,pk,scope:input.scope,owner:owner(),expiresAt,used:false};pending.set(id,x)
   // Recover completed display requests from the one durable grant record after restart.
   x.checked=alreadyGranted(id,x.owner).then(done=>{
    if(done){x.used=true;x.finish?.(null)}
   }).catch(()=>{x.used=true;x.finish?.(null)})
   const timer=setTimeout(()=>{pending.delete(id);x.finish?.(null)},Math.max(1,expiresAt-now()));timer.unref?.()
  }
  if(!present(x)||x.finish||x.pk!==pk||x.scope!==input.scope)return null
  return new Promise(resolve=>{
   const t=setTimeout(()=>x.finish?.(null),8300);t.unref?.()
   x.finish=result=>{clearTimeout(t);x.finish=null;resolve(result)}
   x.desk=desk
  })
 }
 async function manage(op,{id}={},ctx){
  const current=owner()
  if(!current||!ctx?.active?.()||!validId(id))throw Error('Owner required')
  await authorize(ctx)
  if(current!==owner()||!ctx.active())throw Error('Owner changed')
  const x=pending.get(id)
  await x?.checked
  if(!present(x)||op.startsWith('sensor.')&&x.scope!=='housebot-sensor')return {status:'unavailable'}
  if(op==='device.enroll.inspect')return {status:'waiting',expiresAt:x.expiresAt,scope:x.scope,label:profiles.get(x.scope)}
  if(op==='sensor.enroll.inspect')return {status:'waiting',expiresAt:x.expiresAt}
  if(op!=='sensor.enroll.approve'&&op!=='device.enroll.approve')throw Error('Unknown enrollment operation')
  if(!x.finish)return {status:'connecting'}
  const finish=x.finish
  x.used=true
  try{
   const grant=await grantSensor({scope:x.scope,id:x.id,pk:x.pk,desk:x.desk,current,valid:()=>ctx.active()&&x.owner===owner()&&now()<x.expiresAt&&x.finish===finish})
   if(!grant||x.finish!==finish)return {status:'unavailable'}
   finish(grant);return {status:'approved'}
  }finally{if(x.finish===finish)finish(null)}
 }
 return {start,manage}
}
