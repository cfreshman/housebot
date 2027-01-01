import {machine as thMachineConfig} from "../config/machines.mjs"
import {spawn} from 'node:child_process'
import {createInterface} from 'node:readline'
import {randomUUID} from 'node:crypto'
import {writeFileSync} from 'node:fs'
import {join} from 'node:path'
const args=['-T','-o','BatchMode=yes','-o','ConnectTimeout=5','-o','StrictHostKeyChecking=yes','-o',("HostKeyAlias="+thMachineConfig.mediaPiPinnedHost),'-o','ServerAliveInterval=15','-o','ServerAliveCountMax=2',(thMachineConfig.mediaPiSshTarget),("python3 -u "+thMachineConfig.unixOwnerHome+"/pico-lights/jarvis-stream.py")]
const validId=s=>typeof s==='string'&&/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(s)

// Only one fixed indicator process. Prewarm while Jarvis is enabled, never
// block recognition on network I/O. The Pico owns physical timing and expiry.
export function createJarvisLights({launch=()=>spawn('ssh',args,{stdio:['pipe','pipe','ignore'],windowsHide:true}),renew=false,wakeCue=null,renewAfterMs=24000,report=value=>{if(process.env.LOCALAPPDATA)try{writeFileSync(join(process.env.LOCALAPPDATA,'OrbitLocal','housebot-led-status.json'),JSON.stringify(value))}catch{}}}={}){
 let child=null,reader=null,ready=false,desired=null,attempted=null,token=null,confirmed=false,renewTimer=null,remoteCue=false,cueAttempted=null,cueReceipt=null,remoteRate=false,desiredRate='fast'
 const pending=new Map()
 const status=(phase,extra={})=>{if(renew)report({phase,at:Date.now(),active:!!desired,pulse:confirmed,rate:desired?desiredRate:null,cue:cueReceipt,...extra})}
 const cancelRenew=()=>{clearTimeout(renewTimer);renewTimer=null}
 const cleanups=new Set()
 function reset(c){
   if(c!==child)return
   cancelRenew();confirmed=false;pending.clear();reader?.close();reader=null;child=null;ready=false;status('transport-closed')
   if(!c.killed)c.kill()
 }
 function write(op,session,kind=op){
   const c=child
   if(!ready||!c)return false
   try{
     const q=pending.get(session)||[];q.push(kind);pending.set(session,q)
     c.stdin.write(JSON.stringify({op,session,...(remoteRate&&renew&&op==='pulseStart'?{rate:desiredRate}:{})})+'\n',error=>{if(error)reset(c)})
     return true
   }catch{reset(c);return false}
 }
 function flush(){
   if(!ready)return
   for(const session of cleanups)if(write('pulseStop',session))cleanups.delete(session)
   // Never repeat a start after uncertain delivery, since an explicit
   // manual change on the Pico may have cleared it.
   if(desired&&wakeCue&&cueAttempted!==desired){
     const requested=desired;cueAttempted=requested
     if(remoteCue){
       if(write('wakeCue',requested,'wake-cue')){cueReceipt={phase:'requested',at:Date.now()};status('cue-requested')}
     }else{
       // Older Rain stream has no cue capability. Same single approved
       // one-shot route, never send on both paths or retry uncertainty.
       cueReceipt={phase:'fallback',at:Date.now()}
       void Promise.resolve(wakeCue({id:requested,active:()=>desired===requested})).then(r=>{
         if(desired===requested){cueReceipt={phase:r?.state||'unconfirmed',at:Date.now()};status('cue-fallback')}
       }).catch(()=>{})
     }
   }
   if(desired&&desired!==attempted){
     attempted=desired;token=desired;confirmed=false
     if(write('pulseStart',token,'start'))status('requested')
   }
 }
 function scheduleRenew(){
   cancelRenew()
   if(!renew||!desired||!token||!confirmed)return
   renewTimer=setTimeout(()=>{
     if(!desired||!token||!confirmed)return
     // Stock Pico TTL is 32s and a duplicate token cannot renew.
     // Test the same physical pulse before rotating its lease; never
     // revive a manually cleared or expired session.
     if(write('pulseStart',token,'renew-probe'))status('renewal-check')
   },renewAfterMs);renewTimer.unref?.()
 }
 function acknowledge(response){
   if(response.cue===true&&validId(response.session)){
     const q=pending.get(response.session)
     if(q?.[0]==='wake-cue'){
       q.shift();if(!q.length)pending.delete(response.session)
       if(desired===response.session){cueReceipt={phase:response.ok===true?'accepted':'rejected',at:Date.now(),dueAt:Number.isFinite(response.dueAt)?response.dueAt:null};status('cue-receipt')}
     }
     return
   }
   if(response.ok===false){cancelRenew();confirmed=false;pending.clear();status('rejected');return}
   if(response.ok!==true||!validId(response.session)||typeof response.pulse!=='boolean')return
   const id=response.session,q=pending.get(id),kind=q?.shift()
   if(!kind)return
   if(!q.length)pending.delete(id)
   if(kind==='pulseStop'){if(!desired)status('stopped',{pulse:response.pulse});return}
   if(!desired||token!==id)return
   confirmed=response.pulse
   if(!confirmed){cancelRenew();status('not-active');return}
   if(kind==='renew-probe'){
     token=randomUUID()
     if(write('pulseStart',token,'renew-start'))status('renewing')
     return
   }
   if(kind==='rate'){status('rate-active');return}
   status(kind==='renew-start'?'renewed':'active')
   scheduleRenew()
 }
 function prepare(){
   if(child)return
   let c
   try{c=launch()}catch{return}
   child=c
   const r=reader=createInterface({input:c.stdout,crlfDelay:Infinity})
   const deadline=setTimeout(()=>{if(child===c&&!ready)reset(c)},8000);deadline.unref?.()
   c.on('error',()=>{clearTimeout(deadline);reset(c)})
   c.on('exit',()=>{clearTimeout(deadline);reset(c)})
   c.stdin.on('error',()=>reset(c))
   r.on('line',line=>{
     if(c!==child)return
     if(line.length>5000){reset(c);return}
     let response
     try{response=JSON.parse(line)}catch{reset(c);return}
     if(response.ready===true){clearTimeout(deadline);ready=true;remoteCue=response.wakeCue===true;remoteRate=response.pulseRate===true;status('ready');flush()}else acknowledge(response)
   })
 }
 function begin(session){
   if(!validId(session)||desired===session)return
   if(desired)end(desired)
   desired=session;desiredRate='fast';cueReceipt=null;prepare();flush()
 }
 function rate(session,value){
   if(desired!==session||!['fast','slow'].includes(value)||desiredRate===value)return
   desiredRate=value
   if(remoteRate&&token&&attempted===session&&write('pulseStart',token,'rate'))status('rate-requested')
 }
 function end(session){
   if(!validId(session)||desired!==session)return
   desired=null;cancelRenew();confirmed=false
   if(attempted===session&&token){
     cleanups.add(token);token=null
     while(cleanups.size>4)cleanups.delete(cleanups.values().next().value)
     flush()
   }
   status('ending')
 }
 function close(){
   if(desired)end(desired)
   cancelRenew()
   const c=child
   if(!c){cleanups.clear();return}
   // Flush a queued stop before closing the transport. Remote finally and
   // the Pico-side lease cover an interrupted write or receiver crash.
   flush();reader?.close();reader=null;child=null;ready=false;cleanups.clear();pending.clear();confirmed=false;status('closed')
   try{c.stdin.end()}catch{}
   const timer=setTimeout(()=>{if(!c.killed)c.kill()},3000);timer.unref?.()
 }
 return {prepare,begin,rate,end,close}
}


