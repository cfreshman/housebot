import {randomUUID} from 'node:crypto';
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const key=row=>typeof row?.sessionId==='string'&&row.sessionId&&Number.isSafeInteger(row.epoch)?row.sessionId+':'+row.epoch:null;
// Acceptance feedback is a side effect of the exact owner decision receipt,
// not a polled call state or a prerequisite to host/media activation.
export function createConnectingFeedback({speak,voiceIdle=()=>true,ownerActive=()=>true,clock=Date.now,delay=wait,onReceipt=()=>{},startWindowMs=5000}){
 const seen=new Set(),current=new Map();let closed=false;
 const active=e=>!closed&&ownerActive()&&current.get(e.key)===e;
 function accepted(row,decision){
  const k=key(row);if(closed||decision!=='accept'||row?.state!=='accepted'||!k||seen.has(k))return false;
  seen.add(k);if(seen.size>256)seen.delete(seen.values().next().value);
  const e={key:k,callId:row.id,at:clock()};current.set(k,e);
  void (async()=>{
   try{
    // If an incoming cue still owns the existing speech stream, let it drain
    // or cancel naturally. Do not block acceptance or kiosk/media startup.
    while(active(e)&&!voiceIdle()&&clock()-e.at<startWindowMs)await delay(50);
    if(!active(e)||clock()-e.at>=startWindowMs){onReceipt({kind:'connecting-cue-skipped',at:clock()});return}
    onReceipt({kind:'connecting-cue-start',at:clock()});
    const receipt=await speak({text:'Connecting',id:randomUUID(),active:()=>active(e)});
    onReceipt({kind:'connecting-cue-returned',at:clock(),state:receipt?.state??'unconfirmed'});
   }catch{onReceipt({kind:'connecting-cue-unconfirmed',at:clock()})}
  })();
  return true;
 }
 function observe(rows,requestedAt=clock()){
  if(!Array.isArray(rows))return;
  const live=new Set(rows.filter(r=>r.state==='accepted').map(key).filter(Boolean));
  for(const [k,e] of current)if(requestedAt>=e.at&&!live.has(k))current.delete(k);
 }
 function ended(callId){for(const [k,e] of current)if(e.callId===callId)current.delete(k)}
 function close(){closed=true;current.clear()}
 return {accepted,observe,ended,close};
}