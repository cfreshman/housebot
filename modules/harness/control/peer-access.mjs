import {machine as thMachineConfig} from "../config/machines.mjs"
// Enroll the computer and its native conversation with this hub and PC.
// A tool request still belongs to one current phone session and assignment.
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {readFile,writeFile,rename,stat,unlink} from 'node:fs/promises'
import {createHash,randomUUID} from 'node:crypto'
import {loadDesk} from '../messages/credentials.mjs'
const appRoot=()=>join(process.env.LOCALAPPDATA,'OrbitLocal')
const path=()=>join(appRoot(),'codex-peers.json')
const valid=x=>typeof x==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(x)
export function serverIdentity(origin,pk){
 if(typeof pk!=='string'||!pk)throw Error('Missing PC identity.')
 return createHash('sha256').update(JSON.stringify(['th-server-peer-v2',new URL(origin).origin,pk])).digest('hex')
}
let identityCache
async function currentServer(){
 const root=appRoot(),file=join(root,'phone-identity.bin')
 const info=await stat(file,{bigint:true})
 const tag=[root,thMachineConfig.hubOrigin,info.ino,info.size,info.ctimeNs,info.mtimeNs].join('|')
 if(identityCache?.tag===tag)return identityCache.server
 const server=serverIdentity(thMachineConfig.hubOrigin,(await loadDesk(root))?.pk)
 identityCache={tag,server}
 return server
}
async function stored(){
 try{
   const value=JSON.parse(await readFile(path(),'utf8'))
   if(![1,2].includes(value.version)||!Array.isArray(value.grants))throw Error('Invalid Codex peer registry.')
   for(const g of value.grants){
     const legacy=typeof g?.device==='string'&&g.device.length>0&&!Object.hasOwn(g,'server')
     const bound=value.version===2&&!Object.hasOwn(g,'device')&&typeof g.server==='string'&&/^[a-f0-9]{64}$/.test(g.server)
     if(!valid(g?.agent)||!valid(g?.conversation)||!(legacy||bound))throw Error('Invalid Codex peer record.')
   }
   return value.grants
 }catch(e){if(e.code==='ENOENT')return [];throw e}
}
// Only authenticated callers supply a device, from the current relay session.
// Never translate a v1 grant to a different phone without a specific enrollment.
export function sessionGrants(grants,server,device){
 if(!device)return []
 return grants.flatMap(g=>g.server
   ? (g.server===server&&!Object.hasOwn(g,'device')?[{...g,device}]:[])
   : (g.device===device?[g]:[]))
}
export async function peerList(device){
 const grants=await stored()
 if(!device)return grants
 const server=grants.some(g=>g.server)?await currentServer():null
 return sessionGrants(grants,server,device)
}
export function approved(grants,device,agent,conversation){
 if(!valid(agent)||!valid(conversation)||!device)return
 return grants.find(r=>r.device===device&&r.agent===agent&&r.conversation===conversation)
}
export async function peerGrant(host,device,registry=peerList){
 if(!host?.chat?.nativeTools||host.mode!=='codex'||!device)return
 const r=approved(await registry(device).catch(()=>[]),device,host.id,host.chat.link)
 if(r)return {device,conversation:r.conversation}
}
export function bindPeer(grants,host,expected,server,existingOnly=false){
 if(!host?.online||host.mode!=='codex'||!host.chat?.nativeTools||host.chat.access!=='full'||!valid(host.chat.link)||
    !valid(host.id)||host.id!==expected||!/^[a-f0-9]{64}$/.test(server))throw Error('Check the exact connected native receiver and full access.')
 const found=grants.filter(x=>x.agent===host.id||x.name===host.computer)
 if(found.length>1||(!found.length&&existingOnly))throw Error('Expected a unique existing receiver grant.')
 const old=found[0]
 if(old&&(old.agent!==host.id||old.conversation!==host.chat.link||(old.server&&old.server!==server)))
   throw Error('The server, computer or native conversation changed. Review and remove the old grant first.')
 const binding={server,agent:host.id,conversation:host.chat.link,name:host.computer,at:Date.now()}
 return [...grants.filter(r=>r!==old),binding]
}
export async function access(action,name,expected){
 const grants=await stored()
 if(action==='list')return grants.map(({name,agent,at,server})=>({name,agent,at,scope:server?'server':'legacy-phone'}))
 if(!name||!['allow','bind-server','remove'].includes(action))throw Error('Choose list, allow, bind-server or remove and a computer name.')
 const found=grants.filter(x=>x.name===name||x.agent===name)
 if(found.length>1)throw Error('Use a unique linked computer ID.')
 let next=grants.filter(x=>!found.includes(x))
 if(action!=='remove'){
   const {fleet}=await import('./fleet.mjs')
   const server=await currentServer()
   const {computers}=await fleet('computers')
   const hosts=computers.filter(h=>h.id===name||h.computer===name)
   if(hosts.length!==1)throw Error('Choose one connected computer.')
   next=bindPeer(grants,hosts[0],expected,server,action==='bind-server')
   if(server!==await currentServer())throw Error('PC identity changed during enrollment.')
 }else if(!found.length)throw Error('No matching Codex grant.')
 const file=path(),temporary=file+'.'+randomUUID()
 if(JSON.stringify(await stored())!==JSON.stringify(grants))throw Error('Peer registry changed. Recheck enrollment.')
 await writeFile(temporary,JSON.stringify({version:2,grants:next}),'utf8')
 try{await rename(temporary,file)}finally{await unlink(temporary).catch(()=>{})}
 return {computer:name,access:action==='remove'?'removed':'native Codex during assignments',scope:'server'}
}
if(process.argv[1]&&pathToFileURL(resolve(process.argv[1])).href===import.meta.url){
 access(...process.argv.slice(2)).then(result=>console.log(result),e=>{console.error(e.message);process.exitCode=1})
}
