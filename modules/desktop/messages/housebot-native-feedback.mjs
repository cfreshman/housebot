import {spawn} from 'node:child_process'
import {createInterface} from 'node:readline'
import {performance} from 'node:perf_hooks'
const kinds=new Set(['wake','thinking','sleep'])
const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i
const endpoint=/^\{0\.0\.0\.00000000\}\.\{[a-f0-9-]{36}\}$/i
// Dedicated persistent native helper. Never send through group/music buffering.
// No uncertain retry: fallback only if no command was sent to native endpoint.
export function createNativeFeedback({executable,endpointUid,launch=spawn,clock=()=>performance.now(),onReceipt=()=>{}}){
 if(!endpoint.test(endpointUid))throw Error('Exact WASAPI output UID required')
 let child=null,ready=false,serial=0,nextWarm=0
 const pending=new Map()
 function finish(id,value){const x=pending.get(id);if(!x)return;pending.delete(id);clearTimeout(x.timer);const receipt={...value,kind:x.kind,id,dispatchToNativeReceiptMs:clock()-x.at};try{onReceipt(receipt)}catch{}x.resolve(receipt)}
 function stop(){const c=child;child=null;ready=false;serial++;if(c){try{c.stdin.end()}catch{}const t=setTimeout(()=>{if(c.exitCode==null)c.kill()},1200);t.unref?.()}for(const id of pending.keys())finish(id,{state:'uncertain',reason:'native-feedback-stopped'})}
 function warm(){
   if(child||clock()<nextWarm)return
   let c;try{c=launch(executable,['--device-uid',endpointUid],{windowsHide:true,stdio:['pipe','pipe','ignore']})}catch{nextWarm=clock()+3000;return}
   child=c;const g=++serial
   const closed=()=>{if(c!==child)return;nextWarm=clock()+3000;stop()}
   const lines=createInterface({input:c.stdout,crlfDelay:Infinity})
   lines.on('line',raw=>{if(c!==child||g!==serial||raw.length>2000)return;let r;try{r=JSON.parse(raw)}catch{return}
     if(r.type==='ready'&&r.uid===endpointUid){ready=true;try{onReceipt({...r,state:'ready',physicalAudibilityVerified:false})}catch{}}
     else if(r.type==='cue'&&pending.has(r.id)&&['native-submitted','not-started'].includes(r.state)){
       if(r.state==='native-submitted'&&r.uid!==endpointUid){finish(r.id,{state:'uncertain',reason:'endpoint-receipt-mismatch'});return}finish(r.id,r)
     }
   })
   c.on('error',closed);c.on('exit',closed);c.stdin.on('error',closed)
   const t=setTimeout(()=>{if(c===child&&!ready)closed()},3000);t.unref?.()
 }
 function play({kind,id,active}){
   if(!kinds.has(kind)||!uuid.test(id)||!active())return Promise.resolve({state:'not-started',reason:'inactive-or-invalid'})
   if(!ready||!child){warm();return Promise.resolve({state:'not-started',reason:'native-not-ready'})}
   if(pending.has(id))return Promise.resolve({state:'uncertain',reason:'already-dispatched'})
   return new Promise(resolve=>{
     const at=clock();const timer=setTimeout(()=>finish(id,{state:'uncertain',reason:'native-receipt-timeout'}),500);timer.unref?.()
     pending.set(id,{at,timer,resolve,kind})
     try{child.stdin.write(JSON.stringify({id,kind})+'\n',err=>{if(err)finish(id,{state:'uncertain',reason:'native-write-failed'})})}catch{finish(id,{state:'uncertain',reason:'native-write-failed'})}
   })
 }
 return {warm,close:stop,play,ready:()=>ready}
}
export function routeFeedback(native,fallback,kind){
 return async args=>{
  if(!args.active())return {state:'cancelled'}
  if(native){const r=await native.play({...args,kind})
    if(r.state!=='not-started'||r.reason!=='native-not-ready')return r
  }
  if(!args.active())return {state:'cancelled'}
  return fallback(args)
 }
}
