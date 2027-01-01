import {randomUUID} from 'node:crypto'
const uuid=s=>typeof s==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(s)
// Coordinator for optional Housebot events from the existing capture process.
// The adapter never opens another mic. Dependencies are the existing local
// selected decoder, local Housebot reasoning, and verified Rain speech receipt.
export function createHousebotConversation({openDecoder,recognize,recognizeFinal,replayCursor,respond,speak,cue=()=>{},sleepCue=()=>{},thinkingCue=()=>{},onState=()=>{},onHeard=()=>{},active=()=>true}){
 let pendingContext=null,session=null,turn=null,phase='waiting',epoch=0,parts=[],decoder=null,history=[],sendCommand=()=>{},serial=Promise.resolve()
 const state=next=>{phase=next;onState({phase,active:!!session,context:pendingContext?"intercom":null,at:Date.now()})}
 function wipe(){for(const p of parts)p.fill(0);parts=[];const d=decoder;decoder=null;void d?.cancel().catch(()=>{})}
 function stop(){const c=pendingContext;pendingContext=null;c?.resolve(null);epoch++;serial=Promise.resolve();wipe();replayCursor?.clear();session=turn=null;history=[];state('waiting')}
 function command(action,s,t){if(active()&&session===s)try{sendCommand({action,session:s,turn:t})}catch{}}
 function sleeping(){stop();const g=epoch;void Promise.resolve(sleepCue({id:randomUUID(),active:()=>active()&&epoch===g&&!session})).catch(()=>{})}
 function end(s,t,normal=false){command('end',s,t);if(normal)sleeping();else stop()}
 async function handle(msg,reply){
   if(!active()){stop();return}
   if(msg.kind==='housebotStart'&&uuid(msg.session)&&!session&&(!pendingContext||pendingContext.id===msg.session)){sendCommand=reply;session=msg.session;history=[];state('conversation-idle');const s=session;if(!pendingContext)void Promise.resolve(cue({id:s,active:()=>active()&&session===s})).catch(()=>{});return}
   if(!session||msg.session!==session)return
   if(msg.kind==='housebotEnd'){stop();return}
   if(msg.kind==='housebotTurnStart'&&phase==='conversation-idle'&&uuid(msg.turn)){turn=msg.turn;wipe();try{decoder=openDecoder?.(turn)||null}catch{}state('listening');pendingContext?.receipt({kind:'response-onset',at:Date.now()});return}
   if(msg.turn!==turn||phase!=='listening')return
   if(msg.kind==='housebotChunk'){
     if(msg.part!==parts.length||parts.length>=7500||typeof msg.samples!=='string'||msg.samples.length!==3416){end(session,turn);return}
     const pcm=Buffer.from(msg.samples,'base64');if(pcm.length!==2560){pcm.fill(0);end(session,turn);return}
     parts.push(pcm);const d=decoder,s=session,t=turn,g=epoch;
     if(d)try{void d.push(pcm).then(r=>{if(epoch===g&&session===s&&turn===t&&phase==='listening'&&typeof r?.text==='string'&&r.text.trim())onHeard({at:Date.now(),turn:t,text:r.text,partial:true,context:pendingContext?'intercom':null})}).catch(()=>{if(decoder===d){decoder=null;void d.cancel().catch(()=>{})}})}catch{decoder=null;void d.cancel().catch(()=>{})}return
   }
   if(msg.kind!=='housebotTurnEnd')return
   const s=session,t=turn,g=epoch,d=decoder,captured=parts,bytes=msg.bytes;decoder=null;parts=[]
   const context=pendingContext;const current=()=>active()&&epoch===g&&session===s&&turn===t&&(!context||context.active())
   if(msg.part!==captured.length||bytes!==captured.length*2560||bytes<6400){for(const p of captured)p.fill(0);void d?.cancel().catch(()=>{});end(s,t);return}
   const durationMs=captured.length*80;const captureEndedAt=Number.isSafeInteger(msg.captureEndMs)&&msg.captureTimingContinuous===true&&Math.abs(Date.now()-msg.captureEndMs)<3000?msg.captureEndMs:Date.now();
   const captureStartAt=Number.isSafeInteger(msg.captureStartMs)&&msg.captureTimingContinuous===true?msg.captureStartMs:captureEndedAt-durationMs;
   const exactTiming=msg.captureTimingContinuous===true&&Number.isSafeInteger(msg.captureStartMs)&&Number.isSafeInteger(msg.captureEndMs)&&captureEndedAt===msg.captureEndMs;
   const marked=!context&&replayCursor?.markCapture({session:s,turn:t,startAt:captureStartAt,endAt:captureEndedAt,timingContinuous:exactTiming});
   const captureLevels=captured.map((p,i)=>{
     let sum=0;for(let j=0;j<p.length;j+=2){const v=p.readInt16LE(j);sum+=v*v}
     return {at:captureEndedAt-durationMs+(i+1)*80,rms:Math.sqrt(sum/(p.length/2))};
   });
   state('thinking');context?.receipt({kind:'response-endpoint',at:Date.now(),sampleCount:bytes/2})
   if(!context)void Promise.resolve(thinkingCue({id:randomUUID(),active:current})).catch(()=>{})
   let joined=null,prefixJoined=null,replay=null
   try{
     let text=d?await d.finish(bytes).catch(()=>null):null
     const streamDecision=context&&current()?context.classify(text):null;
     if(context&&current())context.receipt({kind:'response-classified',category:streamDecision?'explicit-decision':String(text||'').trim()?'other':'empty',reason:'stream-final',at:Date.now(),sampleCount:bytes/2});
     let finalDecoder=false
     if(marked){
       replay=await replayCursor.retranscribe({session:s,turn:t,explicitOwnerRequest:true,active:current,prefixOnly:true,collectPCM:true}).catch(()=>null)
       if(!current())return
     }
     joined=Buffer.concat(captured,bytes)
     // One final recognition over both exact non-overlapping contiguous intervals.
     // On gaps, the original current capture and each actual clean prefix span
     // are decoded separately; do not insert fabricated silence.
     const contiguous=replay?.status==='complete'&&replay.segments.length>0&&replay.segments.every(x=>x.overlapMs===0)
     if(contiguous){
       prefixJoined=Buffer.concat([...replay.segments.map(x=>x.pcm),joined])
     }
     if(current()&&recognizeFinal&&!streamDecision){
       const verified=await recognizeFinal(prefixJoined??joined,current,t).catch(()=>null)
       if(typeof verified==='string'&&verified.trim()){text=verified;finalDecoder=true}
     }
     if(!text&&current()){text=await recognize(joined,current,t)}
     if(!current())return
     text=String(text||'').trim()
     if(replay&&!(contiguous&&finalDecoder)){
       const earlier=[]
       for(const segment of replay.segments){
         if(!current())return
         if(segment.pcm.length<6400){replay.gaps.push({from:Date.parse(segment.startAt),to:Date.parse(segment.endAt),reason:'too-short-for-local-asr'});continue}
         const words=await recognize(segment.pcm,current,t).catch(()=>null)
         if(typeof words==='string'){segment.text=words;earlier.push(words.trim())}
         else replay.gaps.push({from:Date.parse(segment.startAt),to:Date.parse(segment.endAt),reason:'local-asr-unavailable'})
       }
       text=[...earlier.filter(Boolean),text].filter(Boolean).join(' ')
       if(replay.gaps.length)replay.status='partial'
     }
     if(!current())return
     if(marked)replayCursor.commit({session:s,turn:t})
     const replayReceipt=replay?{...replay,segments:replay.segments.map(({pcm,...span})=>span),currentCapture:{startAt:captureStartAt,endAt:captureEndedAt,source:'current-mic-capture'},combinedFinal:!!(contiguous&&finalDecoder)}:undefined
     if(context){onHeard({at:Date.now(),turn:t,text,partial:false,context:'intercom',startAt:captureStartAt,endAt:captureEndedAt,points:captureLevels,decoder:finalDecoder?'whisper-final':'streaming'});const decision=context.classify(text);context.receipt({kind:"response-classified",category:decision?"explicit-decision":text?"other":"empty",reason:streamDecision?"stream-final-selected":finalDecoder?"whisper-final-selected":"ordinary-fallback",at:Date.now()});if(decision){pendingContext=null;context.resolve(decision);end(s,t);return}command("resume",s,t);turn=null;state("conversation-idle");return}
     onHeard({at:Date.now(),turn:t,text,partial:false,startAt:replay?.requestedStartMs??captureStartAt,endAt:captureEndedAt,points:captureLevels,replay:replayReceipt,decoder:finalDecoder?'whisper-final':'streaming'});
     // The acoustic wake candidate is not an exact word recognizer. Only a
     // newly awakened session needs the verified lexical wake phrase; normal
     // conversation follow-ups do not. Preserve the original words verbatim.
     if(history.length===0&&text&&!/\bhey[\s,!.?-]+jarvis\b/i.test(text)){end(s,t);return}
     if(!text){command('resume',s,t);turn=null;state('conversation-idle');return}
     history.push({role:'user',content:text})
     const result=await respond({session:s,turn:t,history:history.map(x=>({...x})),active:current})
     if(!current())return
     if(typeof result?.speech!=='string'||typeof result.endSession!=='boolean')throw Error('Invalid Housebot response')
     const speech=result.speech.trim()
     if(speech){
       command('speaking',s,t);state('speaking')
       const receipt=await speak({text:speech,id:t,active:current})
       if(!current())return
       if(receipt?.state!=='delivered')throw Error('Housebot speech unconfirmed')
       history.push({role:'assistant',content:speech})
     }
     if(result.endSession){end(s,t,true);return}
     command('resume',s,t);turn=null;state('conversation-idle')
   }catch{if(current()){if(context){context.receipt({kind:"response-error",reason:"ordinary-decoder-unavailable",at:Date.now()});command("resume",s,t);turn=null;state("conversation-idle")}else end(s,t)}}
   finally{for(const p of captured)p.fill(0);joined?.fill(0);prefixJoined?.fill(0);for(const segment of replay?.segments??[])segment.pcm?.fill(0);void d?.cancel().catch(()=>{})}
 }
 function beginContext({id,active:eligible,classify,receipt=()=>{}}){if(session||pendingContext||!active()||!uuid(id)||typeof classify!=="function")return Promise.reject(Error("Conversation busy"));return new Promise(resolve=>{pendingContext={id,active:eligible,classify,receipt,resolve}})}
 return {beginContext,handle:(msg,reply)=>{if(msg.kind==='housebotEnd'&&(msg.session===session||msg.session===pendingContext?.id)){if(msg.reason==='session-silence'&&!pendingContext)sleeping();else stop();return Promise.resolve()}const result=serial.then(()=>handle(msg,reply));serial=result.catch(()=>{});return result},stop,phase:()=>phase}
}
