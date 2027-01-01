// Signaling goes through the existing owner-encrypted RPC, never a public endpoint.
import {fork} from 'node:child_process'
import {randomUUID} from 'node:crypto'
export function makeDirect(){
 const sessions=new Map()
 const keyFor=(id,principal)=>id+'|'+principal
 function close(id,principal){sessions.get(keyFor(id,principal))?.dispose()}
 async function open({id,sdp},principal,allowed,commit){
   if(typeof sdp!=='string'||sdp.length>15000||!sdp.includes('a=fingerprint:sha-256 ')||!sdp.includes('m=application ')||/^m=(audio|video)/m.test(sdp)||(sdp.match(/^m=/gm)||[]).length!==1||!await allowed())throw Error('Direct unavailable')
   close(id,principal)
   const child=fork(new URL('./room-direct-peer.cjs',import.meta.url),[],{windowsHide:true,serialization:'advanced',execArgv:[],stdio:['ignore','ignore','ignore','ipc']})
   const key=keyFor(id,principal),lease=randomUUID()
   return new Promise((ok,no)=>{
     let timer,live=true,answered=false
     function dispose(){
       if(!live)return;live=false;clearTimeout(timer)
       if(sessions.get(key)?.lease===lease)sessions.delete(key)
       if(child.connected)child.disconnect()
       const t=setTimeout(()=>{if(child.exitCode===null)child.kill()},1400);t.unref()
       no(Error('Direct closed'))
     }
     function renew(ms=35000){clearTimeout(timer);timer=setTimeout(dispose,ms);timer.unref()}
     sessions.set(key,{lease,dispose,renew});renew(8500)
     child.on('error',dispose);child.on('exit',dispose)
     child.on('message',async m=>{
       try{
         if(!live||!await allowed())return dispose()
         if(m.type==='answer'&&!answered){answered=true;renew();ok({sdp:m.sdp,lease});return}
         if(m.type!=='packet'||!answered||!Buffer.isBuffer(m.bytes))return dispose()
         const result=await commit(m)
         if(!live||!child.connected)return dispose()
         child.send({type:'ack',result})
       }catch{dispose()}
     })
     child.send({type:'open',sdp})
   })
 }
 function heartbeat({id,lease},principal){const entry=sessions.get(keyFor(id,principal));if(!entry||entry.lease!==lease)return false;entry.renew();return true}
 return {open,close,heartbeat}
}
