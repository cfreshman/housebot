import {channel} from '../../packages/wire/identity.mjs'
import {sealRpc,openRpc} from '../../packages/wire/housebot-rpc.mjs'

// Same wire format as the publisher. Transport must supply the admitted viewer.
export async function deviceSession(authority, desk, record) {
  const {credential,viewerId}=record
  const admitted=await authority.admit({type:'resume',viewerId,credential},desk.pk)
  if(!admitted)throw Error('Device unavailable')
  const grant=await authority.lookup(viewerId)
  if(!grant||grant.pk!==admitted.pk)throw Error('Device unavailable')
  const sender=await channel(desk,admitted.pk,'pc',viewerId)
  const receiver=await channel(record,admitted.desk,'phone',viewerId)
  // Local adapter used in replay. At cutover these halves stay on their original endpoints.
  async function deliver(data) {
    const id=crypto.randomUUID()
    const box=await sealRpc(sender,id,'response',{ok:true,data})
    return (await openRpc(receiver,id,'response',box,'pc')).data
  }
  return {scope:grant.scope,viewerId,deliver}
}
