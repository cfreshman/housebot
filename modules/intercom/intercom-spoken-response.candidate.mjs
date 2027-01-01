import {randomUUID} from 'node:crypto';
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const exact=t=>String(t??'').toLowerCase().trim().replace(/[.!?,]+$/,'').replace(/\s+/g,' ');
export function spokenDecision(text){
 const t=exact(text);
 if(['yes','yes please','yeah','yep','sure','pick up','answer','answer call','answer the call','accept','accept call','accept the call'].includes(t))return 'accept';
 if(['no','no thanks','no thank you','nope','dismiss','dismiss call','dismiss the call','decline','decline call','decline the call','reject','reject the call'].includes(t))return 'decline';
 return null;
}
// local caller name only; no model or tools consuming guest-controlled prompt.
// Pending exact request, one contextual response after actual audible cue receipt.
export function createSpokenIntercom({list,decide,speak,readInterval,recognize,clock=Date.now,pause=wait,ready=()=>true,responseMs=5500,tailMs=700,onReceipt=()=>{}}){
 const seen=new Set();let closed=false,busy=false;
 async function step(){
  if(closed||busy||!ready())return;busy=true;
  try{
   const rows=await list();const r=rows.find(x=>x.state==='requested'&&!seen.has(x.id)&&typeof x.id==='string'&&typeof x.callerName==='string'&&x.callerName.trim());
   if(!r)return;seen.add(r.id);
   // Re-check owner request before speaking or sending the exact decision.
   const current=async()=>!closed&&ready()&&(await list()).some(x=>x.id===r.id&&x.state==='requested');
   if(!await current())return;
   const label=r.kind==='video'?'video intercom':'intercom';
   const started=clock(),deadline=started+30000;const active=()=>!closed&&ready()&&clock()<deadline;
   const result=await speak({text:'Incoming '+label+' from '+r.callerName+'. Would you like to pick up?',id:randomUUID(),active});
   if(result?.state!=='delivered'||!active()||!await current()){onReceipt({kind:'incoming-unconfirmed'});return}
   const from=clock()+tailMs,to=from+responseMs;
   await pause(tailMs+responseMs+400);if(!active()||!await current())return;
   let source;
   try{
    const cap=await readInterval(from,to);
    if(cap.source!=='pc-mic-echo-cancelled'||cap.requestedStartMs!==from||cap.requestedEndMs!==to||!Array.isArray(cap.spans)||cap.spans.length!==1){onReceipt({kind:'response-gap'});return}
    const s=cap.spans[0],a=Date.parse(s.startAt),b=Date.parse(s.endAt);
    if(s.source!==cap.source||a>from+100||b<to-100||a<from-2||b>to+2||!Number.isSafeInteger(s.sampleCount)||s.sampleCount>130000||typeof s.pcmBase64!=='string'||Math.abs((b-a)-s.sampleCount/16)>2){onReceipt({kind:'response-gap'});return}
    source=Buffer.from(s.pcmBase64,'base64');s.pcmBase64='';
    if(source.length!==2*s.sampleCount)return;
    const transcript=await recognize(source,{active});
    const decision=spokenDecision(transcript);
    if(!decision||!active()||!await current()){onReceipt({kind:'response-ambiguous'});return}
    const out=await decide({callId:r.id,decision:decision==='decline'?'reject':decision,allowGuestVideo:r.kind==='video'&&decision==='accept'});
    onReceipt({kind:'response',decision,confirmed:decision==='accept'?out?.state==='accepted':['declined','rejected'].includes(out?.state)});
   }finally{source?.fill(0)}
  }catch{onReceipt({kind:'unavailable'})}finally{busy=false}
 }
 return {step,close(){closed=true},busy:()=>busy};
}
