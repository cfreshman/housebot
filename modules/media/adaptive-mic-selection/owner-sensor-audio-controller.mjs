// Trusted owner controller-side dispatch from its existing authenticated local
// control connection. A supplied background page lifecycle must not touch TV.
// No getUserMedia, no device permission request, no newly bound listener.
export function createOwnerSensorAudioController({openBackgroundReceiver,sendControl}){
 let active=null;
 async function close(reason='owner-closed'){const a=active;active=null;if(!a)return;try{await a.handle?.close()}finally{sendControl({type:'owner-sensor-audio-closed',sourceId:a.g.sourceId,sourceEpoch:a.g.sourceEpoch,epoch:a.g.epoch,reason})}}
 async function handle(m){
  if(m?.type==='owner-sensor-audio-close'){if(active?.g.sourceId===m.sourceId&&active?.g.sourceEpoch===m.sourceEpoch&&active?.g.epoch===m.epoch)await close();return true}
  if(m?.type!=='owner-sensor-audio-open')return false;
  const g=m.grant;
  if(g?.op!=='microphone.live.owner'||g.receiverOnly!==true||g.e2eeRequired!==true||g.video!==false||typeof m.writerCapability!=='string'||!/^[a-f0-9]{64}$/.test(m.writerCapability))return true;
  if(active)await close('source-epoch-changed');
  const a={g,handle:null};active=a;
  try{a.handle=await openBackgroundReceiver({grant:g,writerCapability:m.writerCapability,onReceipt:r=>{if(active!==a)return;const phase=r.type??r.phase;if(phase==='receiver-connected-awaiting-decoded'||phase==='owner-decoded')sendControl({type:'owner-sensor-audio-state',sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch,phase,decodedSamples:r.decodedSamples??0})}});if(active!==a)await a.handle?.close()}catch{await close('background-receiver-unavailable')}
  return true;
 }
 return{handle,close};
}

