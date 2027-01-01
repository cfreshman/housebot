// Control-only bridge on the already existing owner controller IPC.
// No PCM on call/control socket. Exact owner per-source grant and writer
// capability live only in trusted local process; source authorization injectable.
export function createOwnerReceiverControl({fastBridge,authorize,sendControl,clock=Date.now}){
 const active=new Map(),key=g=>g.sourceId+'\0'+g.epoch;
 async function open(g){
  if(g?.op!=='microphone.live.owner'||g.receiverOnly!==true||g.e2eeRequired!==true||!fastBridge.ready||!(await authorize(g)))throw Error('owner source/fast receiver unavailable');
  const k=key(g);if(active.has(k))throw Error('epoch already active');
  const writerCapability=await fastBridge.openRtcEpoch(g),a={g,at:clock(),state:'opening',decodedSamples:0};active.set(k,a);
  if(!sendControl({type:'owner-sensor-audio-open',grant:g,writerCapability})){active.delete(k);fastBridge.closeRtcEpoch(g);throw Error('existing owner controller unavailable')}
  return a;
 }
 async function close(g){const a=active.get(key(g));if(!a)return;active.delete(key(g));fastBridge.closeRtcEpoch(a.g);sendControl({type:'owner-sensor-audio-close',sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch})}
 async function accept(m){
  const a=active.get(key(m));if(!a||m.sourceEpoch!==a.g.sourceEpoch||!(await authorize(a.g)))return false;
  if(m.type==='owner-sensor-audio-closed'){await close(a.g);return true}
  if(m.type!=='owner-sensor-audio-state')return false;
  if(m.phase==='receiver-connected-awaiting-decoded'){a.state=m.phase;a.at=clock();return true}
  if(m.phase==='owner-decoded'&&Number.isSafeInteger(m.decodedSamples)&&m.decodedSamples>a.decodedSamples){a.decodedSamples=m.decodedSamples;a.state='decoded-candidate';a.at=clock();return true}
  return false;
 }
 async function clear(){for(const a of [...active.values()])await close(a.g)}
 return {open,close,accept,clear,status:g=>{const a=active.get(key(g));return a?{state:a.state,observedAt:a.at,decodedSamples:a.decodedSamples,selected:false}:null}};
}

