// Protected resident cutout publication, additive to the already-running audio call.
// Server-issued hostVideoAllowed is required: never infer camera access from
// the guest's own camera-on state or a caller-controlled flag.
export function hostTrackPermissions(participants,audioSid,videoSid=null){
 if(!audioSid||!Array.isArray(participants))throw Error('Accepted audio roster required');
 return participants.filter(p=>p?.role==='guest'&&typeof p.identity==='string'&&p.identity.length>0&&typeof p.participantId==='string').map(p=>({participantIdentity:p.identity,allowAll:false,allowedTrackSids:[audioSid,...(videoSid&&p.hostVideoAllowed===true?[videoSid]:[])]}));
}
export function createHostVideoPublisher({room,sdk,grant,active,createTrack,onPreview=()=>{},onStatus=()=>{}}){
 if(grant?.role!=='resident'||typeof active!=='function'||typeof createTrack!=='function')throw Error('Resident camera owner required');
 const local=room.localParticipant;let current=grant,mode='none',track=null,pub=null,serial=Promise.resolve(),closed=false;
 function audioSid(){return [...local.trackPublications.values()].find(p=>p.source===sdk.Track.Source.Microphone)?.trackSid}
 function permissionRows(videoSid=null){return hostTrackPermissions(current.participants,audioSid(),videoSid)}
 function eligible(){return current.hostVideoAvailable===true&&current.participants?.some(p=>p.role==='guest'&&p.hostVideoAllowed===true)}
 function canAct(){return !closed&&active(current)}
 function applyPermissions(videoSid=null){if(typeof local.setTrackSubscriptionPermissions!=='function')throw Error('Track subscription permission unavailable');local.setTrackSubscriptionPermissions(false,permissionRows(videoSid));}
 async function remove(){const old=pub,src=track;pub=null;track=null;onPreview(null);if(old){try{await local.unpublishTrack(old.track??src.track,false)}finally{src?.close?.()}}else src?.close?.();if(audioSid())local.setTrackSubscriptionPermissions(true,[]);}
 async function reconcile(){if(!canAct()){await remove();return}if(!eligible()||mode==='none'){if(pub||track)await remove();return}
  if(pub&&track){applyPermissions(pub.trackSid);return}
  try{
   const next=await createTrack(mode,()=>canAct()&&eligible());if(!canAct()||!eligible()||!next||next.track.kind!=='video'||next.track.readyState!=='live'){next?.close?.();return}
   // SFU default deny for the not-yet-published track, while preserving audio
   // permission to every already-accepted caller. Then allow the exact SID.
   track=next;applyPermissions();pub=await local.publishTrack(next.track,{name:'intercom-host-cutout',source:sdk.Track.Source.Camera,simulcast:true,videoEncoding:{maxBitrate:900000,maxFramerate:20}});
   if(!canAct()||!eligible()||!pub?.trackSid){await remove();return}applyPermissions(pub.trackSid);onPreview(next.track);onStatus({state:'published',mode,trackSid:pub.trackSid});
  }catch(e){try{await remove()}catch{};onStatus({state:'unavailable',reason:'host-cutout-publication'})}
 }
 function enqueue(fn){const p=serial.then(fn);serial=p.catch(()=>{});return p}
 return {setMode(next){if(!['full','face','none'].includes(next))return Promise.reject(Error('Unknown host view mode'));return enqueue(async()=>{if(mode!==next){mode=next;if(pub||track)await remove()}await reconcile()})},applyRoster(next){return enqueue(async()=>{if(next?.sessionId!==current.sessionId||next.epoch!==current.epoch||next.role!=='resident')return false;current=next;await reconcile();return true})},close(){closed=true;return enqueue(remove)}}
}