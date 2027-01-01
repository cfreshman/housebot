import {spawn} from 'node:child_process'
import {randomUUID} from 'node:crypto'
const wait=ms=>new Promise(r=>setTimeout(r,ms))
// Use the existing local Housebot backend and exact read-only evidence tool
// provider. The subprocess receives transcript history only, not PCM or keys.
export function createLocalHousebotResponder({python,script,repo,state,toolModule,endpoint,keyFile,launch=spawn}){
 return ({history,active})=>new Promise((resolve,reject)=>{
   if(!active())return reject(Error('Conversation closed'))
   const child=launch(python,['-B',script,'--repo',repo,'--state',state,'--tool-module',toolModule,'--endpoint',endpoint,'--key-file',keyFile],{stdio:['pipe','pipe','ignore'],windowsHide:true})
   let output='',settled=false
   const timer=setInterval(()=>{if(!active()){child.kill();done(Error('Conversation closed'))}},250);timer.unref?.()
   function done(error,result){if(settled)return;settled=true;clearInterval(timer);error?reject(error):resolve(result)}
   child.stdout.on('data',p=>{output+=p.toString('utf8')})
   child.on('error',()=>done(Error('Housebot reasoner unavailable')))
   child.on('exit',code=>{if(code!==0||!active())return done(Error('Housebot reasoner unavailable'));try{const result=JSON.parse(output);done(null,result)}catch{done(Error('Invalid Housebot response'))}})
   child.stdin.on('error',()=>done(Error('Housebot reasoner input failed')))
   child.stdin.end(JSON.stringify({history}))
 })
}
function segments(text){
 const result=[];let remaining=text.trim()
 while(remaining.length>220){let i=remaining.lastIndexOf(' ',220);if(i<1)i=220;result.push(remaining.slice(0,i).trim());remaining=remaining.slice(i).trim()}
 if(remaining)result.push(remaining);return result
}
// This is only activated for an explicitly enabled intentional conversation.
// Reuse the existing fixed Rain Talk gain and M5 default, and wait for actual
// fired receipt (not merely submission/queue acceptance). No uncertain retry.
export function createRainConversationSpeaker({timerAction,rainTimers,pause=wait,managedVoice=()=>true,streamSpeak}){
 return async ({text,id,active})=>{
   let index=0,streamed=false,samples=0
   for(const part of segments(text)){
     if(!active())return {state:'cancelled'}
     const rid=index++===0?id:randomUUID()
     if(streamSpeak&&managedVoice()===true){
       let stream
       try{stream=await streamSpeak({text:part,id:rid,active})}catch{return {state:'unconfirmed'}}
       if(stream?.state==='delivered'){streamed=true;samples+=Number.isSafeInteger(stream.samples)?stream.samples:0;if(!active())return {state:'cancelled'};continue}
       if(stream?.state==='cancelled'||!active())return {state:'cancelled'}
       // Explicit no-audio result alone permits batch fallback. Never repeat an uncertain utterance.
       if(streamed||stream?.state!=='unavailable'||stream?.started!==false)return {state:'unconfirmed'}
     }
     let accepted
     const cancel=async()=>{try{await rainTimers({op:'cancel_speech',id:randomUUID(),timerId:rid})}catch{}}
     try{accepted=await timerAction('talk',{id:rid,text:part,voice:'M5'},{ownerOperator:true,connected:active,managedVoice:managedVoice()===true})}catch{if(!active()){await cancel();return {state:'cancelled'}}return {state:'unconfirmed'}}
     let receipt=accepted?.timer
     while(active()&&receipt&&['pending','firing'].includes(receipt.status)){
       await pause(120)
       try{receipt=(await rainTimers({op:'list'})).timers?.find(t=>t.id===rid)}catch{return {state:'unconfirmed'}}
     }
     if(!active()){await cancel();return {state:'cancelled'}}
     if(receipt?.status!=='fired')return {state:'unconfirmed'}
   }
   return streamed?{state:'delivered',streamed:true,provider:'Pocket TTS Charles',samples}:{state:'delivered'}
 }
}
