import {randomUUID} from 'node:crypto';
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const exact=t=>String(t??'').toLowerCase().trim().replace(/[.!?,]+/g,' ').replace(/\s+/g,' ').trim();
import {spokenDecisionDetail,incomingIntercomCue,decisionPayload} from './group-voice-controls.mjs';
export {spokenDecisionDetail};
export function spokenDecision(text){return spokenDecisionDetail(text)?.decision??null}
// Exact pending request only; start the existing contextual decoder at the
// same time as the known playback cue. No post-drain capture or second ASR.
export function createSpokenIntercom({list,decide,speak,listenResponse,clock=Date.now,ready=()=>true,onReceipt=()=>{},onContextStart=()=>{},onContextEnd=()=>{},cueStarted=()=>true}){
 const seen=new Set();let closed=false,busy=false;
 async function step(){
  if(closed||busy||!ready())return;busy=true;let contextId=null;
  try{
   const rows=await list();const r=rows.find(x=>x.state==='requested'&&!seen.has(x.id)&&typeof x.id==='string'&&typeof x.callerName==='string'&&x.callerName.trim());
   if(!r)return;seen.add(r.id);contextId=r.id;onReceipt({kind:'request',at:clock()});
   const current=async()=>!closed&&ready()&&(await list()).some(x=>x.id===r.id&&x.state==='requested');
   if(!await current())return;
   const cueText=incomingIntercomCue(r,rows);
   // A caller label can itself contain a reply word. Never treat an exact
   // contiguous fragment of the known cue as resident consent.
   const cueWords=' '+exact(cueText)+' ';
   const decisionFor=text=>{const t=exact(text);return t&&!cueWords.includes(' '+t+' ')?spokenDecisionDetail(text):null};
   let pending=true,deciding=false,checking=false,finished=false,cueResult=null;const deadline=clock()+45000,cueId=randomUUID();
   const active=()=>!closed&&ready()&&pending&&!finished&&clock()<deadline;
   const watch=setInterval(()=>{if(checking||deciding)return;checking=true;void current().then(v=>pending=v).catch(()=>pending=false).finally(()=>checking=false)},750);watch.unref?.();
   try{
    
    const response=(async()=>{
     while(active()&&!cueResult&&!cueStarted(cueId))await wait(50);
     if(!active()||(!cueStarted(cueId)&&cueResult?.state!=='delivered'))return;
     onReceipt({kind:'recognition-start',at:clock(),bargeIn:true,reason:cueStarted(cueId)?'native-pcm-submitted':'completed-fallback'});
     while(active()){
      let transcript;try{transcript=await listenResponse({active,onReceipt,cueText})}catch{if(!active()||!await current())return;onReceipt({kind:'response-retry',at:clock()});await wait(250);continue}
      const normalized=exact(transcript);onReceipt({kind:'recognition-returned',at:clock(),category:!normalized?'empty':cueWords.includes(' '+normalized+' ')?'known-cue':spokenDecision(transcript)?'explicit-decision':'other'});
      const decision=decisionFor(transcript);
      if(!decision){onReceipt({kind:'response-ambiguous',at:clock()});if(!active()||!await current())return;await wait(100);continue}
      if(!active())return;if(!await current()){pending=false;return}
      deciding=true;
      const out=await decide(decisionPayload(r,decision));
      pending=false;finished=true;
      onReceipt({kind:'response',at:clock(),decision:decision.decision,confirmed:decision.decision==='accept'?out?.state==='accepted':['declined','rejected'].includes(out?.state)});
      return
     }
    })();
    onReceipt({kind:'cue-start',at:clock()});
    const cue=Promise.resolve().then(()=>speak({text:cueText,id:cueId,active})).then(result=>{cueResult=result;
     onReceipt({kind:'cue-returned',at:clock(),state:result?.state,streamed:result?.provider==='Pocket TTS Charles',sourceSamples:Number.isSafeInteger(result?.samples)?result.samples:null});
     // Native playback-ready lease ducks during actual PCM. If still pending
     // after source drain, retain the same duck through the response outcome.
     if(result?.state==='delivered'&&active())onContextStart({id:r.id,active});
    }).catch(()=>{cueResult={state:'unconfirmed'};onReceipt({kind:'incoming-unconfirmed',at:clock()})});
    try{await response}finally{await cue;finished=true}
   }finally{pending=false;clearInterval(watch)}
  }catch{onReceipt({kind:'unavailable',at:clock()})}finally{try{if(contextId)onContextEnd({id:contextId})}finally{busy=false}}
 }
 return {step,close(){closed=true},busy:()=>busy};
}
