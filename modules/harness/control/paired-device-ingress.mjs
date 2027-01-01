// The receiver independently opens the exact original encrypted QR-device
// request; no local caller can assert a viewer's role using a plain identifier.
import {openRpc} from '../messages/site/public/housebot/housebot-rpc.mjs'
const uuid=v=>typeof v==='string'&&/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(v)
export function pairedDeviceIngress({authority,owner,viewerChannel,ingress,allowSend=()=>true}){
 const current=async(viewer,home,pk)=>{const g=await authority.lookup(viewer);return owner()===home&&g?.owner===home&&g.viewerId===viewer&&g.scope==='housebot-app'&&g.pk===pk}
 return async envelope=>{
  if(!envelope||!uuid(envelope.id)||!uuid(envelope.viewerId)||typeof envelope.box!=='string'||envelope.box.length>45000)throw Error('Invalid owner workspace request')
  const home=owner(),grant=await authority.lookup(envelope.viewerId)
  if(!home||!grant||!await current(envelope.viewerId,home,grant.pk))throw Error('Owner device unavailable')
  const keys=await viewerChannel(grant)
  const request=await openRpc(keys,envelope.id,'request',envelope.box,'phone')
  if(request?.op!=='harness.workspace'||!['message','message.status','chat'].includes(request.input?.operation)||!await current(envelope.viewerId,home,grant.pk))throw Error('Owner workspace operation unavailable')
  // Role/scope/home and device principal derive only from verified pairing.
  // `active` is a local authority lifetime observation; durable write checks
  // current binding, while `authorize` performs a fresh grant lookup.
  const context={homeId:home,ownerId:grant.viewerId,role:'owner',scope:'harness.workspace',active:()=>owner()===home,principal:{kind:'paired-owner-device',deviceId:grant.viewerId}}
  if(request.input.operation==='message'&&!allowSend())throw Error('System hibernating. Wake it in Settings before starting work.');return request.input.operation==='message'?ingress.submit(request.input.args,context):request.input.operation==='chat'?ingress.history(request.input.args,context):ingress.delivery(request.input.args?.id,context)
 }
}

