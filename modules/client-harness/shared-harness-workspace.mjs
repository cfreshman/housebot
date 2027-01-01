// Shared existing owner device pairing, no legacy device grant conversion.
import {scopedConnection} from '/housebot/housebot-connect.mjs'
import {createClient} from '/housebot/housebot-rpc.mjs'
import {stationOwnerInvitation,ownerTargetsForOrigin} from './housebot-owner-qr.mjs'
export async function sharedHarnessWorkspace(invitation,{onState=()=>{}}={}){
 const origin=location.origin
 const match=invitation?stationOwnerInvitation(invitation.url,ownerTargetsForOrigin(origin)):null
 if(invitation&&!match)throw Error('Scan a Station QR for this home.')
 const open=async credentials=>{const client=createClient({...credentials,url:origin.replace(/^http/,'ws')+'/realtime/v1?lane=housebot',onState});try{await client.connect();return client}catch(e){client.close();throw e}}
 let client,prior=await scopedConnection()
 // Resume an already paired owner before claiming a new code, preserving device records.
 if(prior)try{client=await open(prior)}catch{}
 if(!client&&match)client=await open(await scopedConnection(match.grant))
 if(!client)return null
 let pending=Promise.resolve();const call=(op,input)=>{const result=pending.then(()=>client.request(op,input));pending=result.catch(()=>{});return result};return {request:async(operation,args={})=>{const r=await call('harness.workspace',{operation,args});if(r?.error)throw Error(r.error);if(!Object.hasOwn(r??{},'result'))throw Error('Workspace response unavailable');return r.result},approvalPending:()=>call('approval.pending',{}),approvalDecision:args=>call('approval.decision',args),close:()=>client.close()}
}
