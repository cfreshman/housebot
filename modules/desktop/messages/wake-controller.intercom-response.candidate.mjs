import {spawn} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {createInterface} from 'node:readline'
import {writeFileSync} from 'node:fs'
import {join} from 'node:path'
import {randomUUID} from 'node:crypto'
import {spokenDecisionDetail} from '../Housebot/intercom/intercom-spoken-response.live-candidate.mjs'
const validId=s=>typeof s==='string'&&/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(s)
const python=fileURLToPath(new URL('../work/wake-word-venv/Scripts/python.exe',import.meta.url))
const script=fileURLToPath(new URL('./wake_word.py',import.meta.url))

// Opt-in, bounded owner-companion lease. No MCP tool or arbitrary command path.
// Only this explicitly installed, local microphone process may supply PCM.
export function wakeController({capture,recognize,stream,indicator,ttl=35000,housebot=null}){
 capture??=()=>spawn(python,['-B',script,'--enabled',...(housebot?['--housebot-model',housebot.modelPath,'--housebot-threshold',String(housebot.threshold)]:[])],{stdio:[housebot?'pipe':'ignore','pipe','ignore'],windowsHide:true})
 let child=null,lease=null,session=null,parts=[],decoder=null,finishing=null,timer,busy=false,phase='off'
 let contextual=null;let generation=0,active=()=>false,send=async()=>{},parkExit=null,housebotIndicatorSession=null,housebotRateTimer=null
 const failure=reason=>{
   // Latest bounded reason only; never store an error string, transcript or PCM.
   if(process.env.LOCALAPPDATA)try{writeFileSync(join(process.env.LOCALAPPDATA,'OrbitLocal','jarvis-last-error.json'),JSON.stringify({reason,at:Date.now()}))}catch{}
 }
 const event=(kind,extra={})=>{if(active())void Promise.resolve(send({kind,lease,body:housebot?'Hey Housebot':'Hey Jarvis',...extra})).catch(()=>{})}
 const clear=()=>{if(session)indicator?.end(session);if(decoder)void decoder.cancel().catch(()=>{});decoder=null;for(const p of parts)p.fill(0);parts=[];session=null}
 function syncHousebotRate(){
   const id=housebotIndicatorSession;if(!id)return
   const ph=housebot.conversation.phase()
   if(ph==="waiting"){indicator?.end(id);housebotIndicatorSession=null;clearInterval(housebotRateTimer);housebotRateTimer=null;return}
   indicator?.rate?.(id,["thinking","speaking"].includes(ph)?"slow":"fast")
 }
 function cancelContext(){
   const x=contextual;contextual=null;if(!x)return;
   clearInterval(x.watch);if(child===x.child&&child.stdin?.writable)try{child.stdin.write(JSON.stringify({action:'intercom-session-close',session:x.id})+'\n')}catch{}
   housebot?.conversation.stop();x.reject(Error('Context ended'));
 }
 function openIntercomResponse({active:eligible=()=>false,onReceipt=()=>{},cueText=''}={}){
   if(contextual||!child||!active()||!eligible()||!housebot||housebot.conversation.phase()!=='waiting'||phase!=='ready'||typeof cueText!=='string'||!cueText||cueText.length>512)return Promise.reject(Error('Contextual capture unavailable'));
   const c=child,id=randomUUID(),normalize=t=>String(t??'').toLowerCase().trim().replace(/[.!?,]+/g,' ').replace(/\s+/g,' ').trim(),cueWords=' '+normalize(cueText)+' ';
   const classify=t=>{const word=normalize(t);if(!word||cueWords.includes(' '+word+' '))return null;return spokenDecisionDetail(t)};
   return new Promise((resolve,reject)=>{
     const x={child:c,id,reject};contextual=x;
     x.watch=setInterval(()=>{if(contextual===x&&(!eligible()||!active()||child!==c))cancelContext()},100);x.watch.unref?.();
     const result=housebot.conversation.beginContext({id,active:eligible,classify,receipt:onReceipt});
     result.then(decision=>{if(contextual!==x)return;contextual=null;clearInterval(x.watch);if(decision)resolve(decision.utterance);else reject(Error('Context closed'))},()=>{if(contextual===x)cancelContext()});
     try{c.stdin.write(JSON.stringify({action:'intercom-session-open',session:id})+'\n')}catch{cancelContext()}
   })
 }
 function stop(){
   cancelContext();
   housebot?.feedback?.close();
   generation++;clearInterval(housebotRateTimer);housebotRateTimer=null;housebotIndicatorSession=null;housebot?.conversation.stop();clearTimeout(timer);clear();if(finishing)void finishing.cancel().catch(()=>{});finishing=null;busy=false;const prior=child;child=null;lease=null;phase='off'
   if(prior&&!prior.killed)prior.kill()
   indicator?.close()
   active=()=>false;send=async()=>{}
 }
 function renewExpiry(){clearTimeout(timer);timer=setTimeout(stop,ttl);timer.unref?.()}
 function status(){event('wakeStatus',{phase})}
 async function handle(msg,c){
   if(c!==child||!active()){if(c===child)stop();return}
   if(msg.kind==='ready'){phase='ready';status();return}
   if(msg.kind?.startsWith('housebot')){
     if(!housebot)return
     if(msg.kind==='housebotEnd'&&housebotIndicatorSession===msg.session){indicator?.end(msg.session);housebotIndicatorSession=null;clearInterval(housebotRateTimer);housebotRateTimer=null}
     await housebot.conversation.handle(msg,value=>{
       if(c!==child||!active())return
       if(value.action==='end'&&housebotIndicatorSession===value.session){indicator?.end(value.session);housebotIndicatorSession=null;clearInterval(housebotRateTimer);housebotRateTimer=null}
       if(c.stdin?.writable)c.stdin.write(JSON.stringify(value)+'\n')
     })
     if(c===child&&active()&&msg.kind==='housebotStart'&&validId(msg.session)&&!housebotIndicatorSession&&['conversation-idle','listening'].includes(housebot.conversation.phase())){
       housebotIndicatorSession=msg.session;indicator?.begin(msg.session);clearInterval(housebotRateTimer);housebotRateTimer=setInterval(syncHousebotRate,25);housebotRateTimer.unref?.();syncHousebotRate()
     }
     if(c===child&&housebotIndicatorSession===msg.session)syncHousebotRate()
     return
   }
   if(housebot&&['wake','chunk','cancel','end'].includes(msg.kind))return
   if(msg.kind==='error'){failure(['wake_inference','voice_inference','microphone','frame_processing'].includes(msg.reason)?msg.reason:'capture_error');phase='error';status();stop();return}
   if(busy)return
   if(!validId(msg.session))return
   if(msg.kind==='wake'){
     clear();session=msg.session;indicator?.begin(session);try{decoder=stream?.(session)||null}catch{}phase='listening';status();return
   }
   if(session!==msg.session)return
   if(msg.kind==='cancel'){clear();phase='ready';status();return}
   if(msg.kind==='chunk'){
     if(msg.part!==parts.length||parts.length>=7500||typeof msg.samples!=='string'||msg.samples.length!==3416){clear();phase='ready';status();return}
     const pcm=Buffer.from(msg.samples,'base64')
     if(pcm.length!==2560){pcm.fill(0);clear();phase='ready';status();return}
     parts.push(pcm)
     const current=decoder
     if(current)try{void current.push(pcm).catch(()=>{if(decoder===current){decoder=null;void current.cancel().catch(()=>{})}})}catch{decoder=null;void current.cancel().catch(()=>{})}
     return
   }
   if(msg.kind!=='end')return
   if(msg.part!==parts.length||msg.bytes!==parts.length*2560||msg.bytes<7680){clear();phase='ready';status();return}
   const id=session,captured=parts,bytes=msg.bytes,epoch=generation,streamed=decoder
   let pcm=null
   parts=[];decoder=null;finishing=streamed;clear();busy=true;phase='transcribing';status()
   try{
     // Current PC transcription pipeline. A future streaming decoder can
     // replace this callback without modifying owner authorization/routing.
     const eligible=()=>epoch===generation&&active()
     let output=streamed?await streamed.finish(bytes).catch(()=>null):null
     if(!output&&eligible()){
       pcm=Buffer.concat(captured,bytes)
       for(const p of captured)p.fill(0)
       output=await recognize(pcm,eligible,id)
     }
     let body=String(output||'').trim()
     body=body.replace(/^hey\s+jarvis[,.!\s]*/i,'').trim()
     if(epoch===generation&&active()&&body&&body.length<=8000)event('wakeTranscript',{request:id,body})
   }catch{if(epoch===generation&&active()){failure('decoder');phase='error';status()}}
   finally{if(finishing===streamed)finishing=null;void streamed?.cancel().catch(()=>{});for(const p of captured)p.fill(0);pcm?.fill(0);if(epoch===generation){busy=false;phase='ready';status()}}
 }
 function control(msg,context){
   if(!validId(msg.lease)||typeof msg.enabled!=='boolean'||!context.active())return
   if(msg.enabled===false){if(msg.lease===lease)stop();return}
   if(lease&&lease!==msg.lease&&active()){
     void Promise.resolve(context.send({kind:'wakeStatus',lease:msg.lease,body:'Hey Jarvis',phase:'busy'})).catch(()=>{})
     return
   }
   if(child&&lease===msg.lease){housebot?.feedback?.warm();indicator?.prepare();renewExpiry();status();return}
   stop();active=context.active;send=context.send;lease=msg.lease;housebot?.feedback?.warm();indicator?.prepare();renewExpiry();phase='starting';status()
   let c
   try{c=capture();child=c}
   catch{failure('capture_start');phase='error';status();stop();return}
   const line=createInterface({input:c.stdout,crlfDelay:Infinity})
   line.on('line',raw=>{
     if(c!==child)return
     if(raw.length>5000){failure('capture_protocol');stop();return}
     try{void handle(JSON.parse(raw),c).catch(()=>{failure('capture_protocol');stop()})}catch{failure('capture_protocol');stop()}
   })
   c.on('error',()=>{if(c===child){failure('capture_process');phase='error';status();stop()}})
   c.on('exit',()=>{if(c===child){failure('capture_exit');phase='error';status();stop()}})
 }
 async function park(){
   if(!['ready','off','error'].includes(phase)||busy||session||housebot&&housebot.conversation.phase()!=='waiting')return {state:'busy'}
   if(child&&!parkExit){
     const c=child
     const exited=new Promise(resolve=>{if(c.exitCode!=null)resolve();else c.once('exit',resolve)})
     parkExit=exited.then(()=>{parkExit=null});stop()
   }else stop()
   if(!parkExit)return {state:'unloaded'}
   const done=await Promise.race([parkExit.then(()=>true),new Promise(resolve=>{const t=setTimeout(()=>resolve(false),8000);t.unref?.()})])
   return {state:done?'unloaded':'pending'}
 }
 return {control,stop,park,openIntercomResponse,phase:()=>housebot&&housebot.conversation.phase()!=='waiting'?housebot.conversation.phase():phase}
}
