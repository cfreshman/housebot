// Cue intents only. Existing room speaker capability supplies speech/playback;
// accepted call media receipts supply connected-state. No ambient capture.
export function createIntercomCues({speakIncoming,resolveOutput,onError=()=>{}}){
 const notified=new Set();
 return {async incoming(r){
  if(r?.state!=='requested'||typeof r.id!=='string'||typeof r.callerName!=='string'||notified.has(r.id))return false;
  const out=await resolveOutput(r);if(!out?.destinationId)return false;notified.add(r.id);
  try{await speakIncoming({callId:r.id,destinationId:out.destinationId,text:r.callerName+' is calling. Accept or decline.'});return true}
  catch(e){onError({callId:r.id,kind:'incoming-cue-unavailable'});return false}
 }};
}
// Connected means actual local audio publication and at least one accepted
// remote audio receipt, not just a room token or a rendered screen.
export function createConnectedCue({active,play}){
 let local=false,remote=false,fired=false;
 return receipt=>{if(!active()||fired)return;if(receipt?.type==='local-audio-published')local=true;
  if(receipt?.type==='track-subscribed'&&receipt.kind==='audio')remote=true;
  if(local&&remote){fired=true;void Promise.resolve(play()).catch(()=>{})}
 };
}
// Browser-local, one original non-musical 80ms connected tone. Call only after
// accepted call media proof; context must already be resumed by user gesture.
export function connectedBeep(context,destination,active){
 if(!active()||context.state!=='running')return false;
 const osc=context.createOscillator(),g=context.createGain(),t=context.currentTime;
 osc.frequency.value=660;osc.type='sine';g.gain.setValueAtTime(0,t);g.gain.linearRampToValueAtTime(.035,t+.008);g.gain.linearRampToValueAtTime(0,t+.08);osc.connect(g).connect(destination);osc.onended=()=>{osc.disconnect();g.disconnect()};osc.start(t);osc.stop(t+.085);return true;
}
