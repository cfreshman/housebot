import {createClient} from '../wire/housebot-rpc.mjs'
import {channel} from '../wire/identity.mjs'

// The existing publisher uses one outstanding request per connection.
// Accept an already-authorized in-memory session from the owning application.
export async function ownerClient({url,record,ticket,WebSocketImpl}){
 const {desk,viewerId,credential,code}=record
 const keys=await channel(record,desk,'phone',viewerId??code)
 const open=()=>createClient({keys,url,WebSocketImpl,ticket:ticket??(async()=>({type:'resume',viewerId,credential}))})
 const rpc=open()
 let serial=Promise.resolve()
 function request({op,input={}}){
  const result=serial.then(()=>rpc.request(op,input))
  serial=result.catch(()=>{})
  return result
 }
 return {request,open,close:()=>rpc.close()}
}
