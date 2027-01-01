/** Owner-authorized source adapter for existing base audio renderer.
 * One explicitly admitted continuous source; no network, device selection,
 * guest credential, microphone capture, raw persistence, or physical output.
 * The sink is the base audio renderer's existing scoped source interface.
 */
export function createAcceptedBaseVoiceSource({currentAdmission,selectedOutput,openBaseSource,clock=()=>performance.now()}){
 if(typeof currentAdmission!=='function'||typeof selectedOutput!=='function'||typeof openBaseSource!=='function')throw Error('Base source integration required');
 let active=null;
 const same=(a,b)=>!!a&&!!b&&a.sessionId===b.sessionId&&a.epoch===b.epoch;
 function end(){const old=active;active=null;old?.sink.close()}
 function start(admission){
  if(!same(admission,currentAdmission())||currentAdmission()?.accepted!==true||!admission.accepted||typeof admission.sessionId!=='string'||!Number.isSafeInteger(admission.epoch))throw Error('Accepted source admission required');
  const destination=selectedOutput();if(typeof destination!=='string'||!destination)throw Error('Owner-selected base output required');
  if(active&&same(active.admission,admission)&&active.destination===destination)return;
  end();const sink=openBaseSource({kind:'accepted-call',sourceClass:'voice',route:{mode:'members',deviceIds:[destination]},sessionId:admission.sessionId,epoch:admission.epoch});
  if(!sink||typeof sink.write!=='function'||typeof sink.close!=='function')throw Error('Base source unavailable');
  active={admission:{...admission},destination,sink,last:null,sequence:0,anchor:null};
 }
 function offer(meta,pcm){
  const a=active;
  if(!a||!same(a.admission,currentAdmission())||currentAdmission()?.accepted!==true||selectedOutput()!==a.destination){end();return false}
  // Decode graph is SOURCE audio now, never a false physical-reference claim.
  if(!same(a.admission,meta)||meta.sourceClass!=='intercom'||meta.sourceRole!=='accepted-remote-audio'||meta.physicalVerified!==false||meta.clockBasis!=='browser-graph-sample-clock'||meta.rate!==48000||meta.channels!==2||!Number.isSafeInteger(meta.startFrame)||meta.startFrame<0||!Number.isSafeInteger(meta.frames)||meta.frames<1||meta.frames>2048||!Number.isSafeInteger(meta.discontinuityFrames??0)||(meta.discontinuityFrames??0)<0||!(pcm instanceof Float32Array)||pcm.length!==meta.frames*2||!pcm.every(Number.isFinite))return false;
  if(a.last!==null&&meta.startFrame<a.last)return false; // no replay/duplicate
  const at=clock();
  if(a.anchor===null||a.last!==meta.startFrame||meta.discontinuityFrames){a.anchor=at-meta.startFrame/48}
  const sampleTime=a.anchor+meta.startFrame/48;
  // Preserve decoded sample lattice without inventing hardware/speaker time.
  if(!Number.isFinite(sampleTime)||sampleTime>at+40||at-sampleTime>80){a.anchor=at-meta.startFrame/48}
  const captureTimeMs=a.anchor+meta.startFrame/48;
  a.last=meta.startFrame+meta.frames;
  // Synchronous bounded admission to existing base audio, no second queue.
  return a.sink.write({sequence:a.sequence++,captureTimeMs,rate:48000,samples:pcm,discontinuityFrames:meta.discontinuityFrames??0})===true;
 }
 return {start,offer,end,status:()=>({active:!!active,destination:active?.destination??null,framesThrough:active?.last??0})};
}
