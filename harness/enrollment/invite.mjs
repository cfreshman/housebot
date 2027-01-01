// Shared wire format. Board keys are distinct from chat, pairing and relay keys.
import {encode,decode,random,hash} from '../../packages/wire/identity.mjs'
const bytes=s=>new TextEncoder().encode(s)
const text=b=>new TextDecoder('utf-8',{fatal:true}).decode(b)
const folder='turtle-hares/board/v1/'
export async function boardKey(seed){
 const material=await crypto.subtle.importKey('raw',decode(seed),'HKDF',false,['deriveBits'])
 return encode(await crypto.subtle.deriveBits({name:'HKDF',hash:'SHA-256',salt:bytes(folder),info:bytes('workspace')},material,256))
}
async function key(secret){
 return crypto.subtle.importKey('raw',decode(secret),'AES-GCM',false,['encrypt','decrypt'])
}
async function seal(secret,context,value){
 const iv=random(12),additionalData=bytes(folder+context)
 const box=encode(await crypto.subtle.encrypt({name:'AES-GCM',iv:decode(iv),additionalData},await key(secret),bytes(JSON.stringify(value))))
 return {iv,box}
}
async function open(secret,context,row){
 const raw=await crypto.subtle.decrypt({name:'AES-GCM',iv:decode(row.iv),additionalData:bytes(folder+context)},await key(secret),decode(row.box))
 return JSON.parse(text(raw))
}
export async function issueInvite(secret,label){
 label=label.trim()
 if(!label||label.length>42)throw Error('Choose a name for the computer.')
 const code=random(18),id=crypto.randomUUID(),proof=await hash(folder+'invite/'+code)
 const wrap=await hash(folder+'wrap/'+code)
 const tag=await seal(secret,'label/'+id,label)
 return {code,request:{label:tag.iv+'.'+tag.box,id,proof,...await seal(wrap,'invite/'+id,{key:secret})}}
}
export async function connectionLabel(secret,entry){
 const [iv,box]=entry.label.split('.')
 return open(secret,'label/'+entry.id,{iv,box})
}
export async function claimInvite(code,post){
 code=code.trim()
 if(!/^[\w-]{24}$/.test(code))throw Error('Paste the complete connection code.')
 const proof=await hash(folder+'invite/'+code),wrap=await hash(folder+'wrap/'+code)
 const reply=await post('board-claim',{proof})
 const item=await open(wrap,'invite/'+reply.id,reply)
 if(decode(item.key).length!==32)throw Error('Invalid board key.')
 return {label:await connectionLabel(item.key,reply),id:reply.id,key:item.key}
}
export {seal, open}
