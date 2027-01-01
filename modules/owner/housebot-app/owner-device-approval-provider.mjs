// Runs only in trusted owner publisher after the original QR viewer channel is
// authenticated by existing Housebot RPC. No decision inferred from chat text.
const id=v=>typeof v==='string'&&/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(v)
export function ownerDeviceApprovalProvider({authority,ownerCode,activeOwner,post}){
 const active=async ctx=>{const g=ctx?.viewerId&&await authority.lookup(ctx.viewerId);return ctx?.active?.()===true&&activeOwner()===ownerCode&&g?.viewerId===ctx.viewerId&&g.owner===ownerCode&&g.scope==='housebot-app'}
 return {handles:op=>['approval.pending','approval.decision'].includes(op),async request(req,ctx){
  if(!await active(ctx))throw Error('Owner approval device unavailable')
  const scope={device:ownerCode,viewer:ctx.viewerId}
  if(req.op==='approval.pending'){const result=await post('app-owner-pending',scope);if(!await active(ctx))throw Error('Owner approval scope ended');return result}
  const {id:requestId,order,agent,decision}=req.input??{}
  if(req.op!=='approval.decision'||!id(requestId)||!id(order)||!id(agent)||decision?.id!==requestId||decision.device!=='approval/'+agent+'/'+order||decision.from!=='phone'||typeof decision.iv!=='string'||typeof decision.box!=='string'||decision.box.length>14000)throw Error('Invalid explicit approval decision')
  const pending=await post('app-owner-pending',scope)
  if(!pending.requests?.some(r=>r.id===requestId&&r.assignment===order&&r.agent===agent))throw Error('Approval unavailable or already answered')
  if(!await active(ctx))throw Error('Owner approval scope ended')
  const result=await post('app-owner-decision',{...scope,id:requestId,order,agent,decision})
  if(result?.ok!==true)throw Error('Approval decision unconfirmed')
  if(!await active(ctx))throw Error('Owner approval scope ended')
  return result
 }}
}
