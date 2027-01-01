const validGrant=g=>g?.ok===true&&g.type==='intercom-grant'&&g.accepted===true&&typeof g.sessionId==='string'&&Number.isSafeInteger(g.epoch)&&typeof g.participantId==='string'&&['resident','guest'].includes(g.role)&&g.audio?.room&&g.audio?.identity&&g.audio?.token&&g.audio?.url;
const isActive=(g,current)=>validGrant(g)&&current({sessionId:g.sessionId,epoch:g.epoch,participantId:g.participantId})===true;
/** The caller invokes only after an explicit call UI action and accepted grant.
 * createCallMic must return a call-scoped MediaStreamTrack and selective AEC
 * source receipt. attachCallAudio must use the dedicated managed intercom graph,
 * not both a native <audio> and the graph. No getUserMedia on entry/request.
 */
export async function joinIntercom({sdk,grant,current,createCallMic,createGuestCamera,attachCallAudio,attachGuestVideo,refreshRoster,onReceipt=()=>{},onState=()=>{},mode='call-only',denoise=false,video=false}){
 if(!validGrant(grant)||typeof current!=='function'||!isActive(grant,current)||typeof createCallMic!=='function'||typeof attachCallAudio!=='function')throw Error('Accepted live intercom admission required');
 if(!['call-only','all-known'].includes(mode)||grant.role==='guest'&&mode!=='call-only')throw Error('Unsupported local AEC choice');
 if(video&&(grant.role!=='guest'||!grant.videoAllowed||typeof createGuestCamera!=='function'))throw Error('Guest camera not accepted');
 const room=new sdk.Room({adaptiveStream:true,dynacast:true});let closed=false,mic=null,cam=null,watch=null,roster=new Map(),local=[],remote=new Map(),serial=Promise.resolve();
 const context={sessionId:grant.sessionId,epoch:grant.epoch,participantId:grant.participantId,role:grant.role};
 const active=()=>!closed&&isActive(grant,current);
 const receipt=(type,extra={})=>onReceipt({...context,type,at:Date.now(),...extra});
 function updateRoster(rows){if(!Array.isArray(rows))return;for(const p of rows)if(p?.identity&&p.participantId&&['resident','guest'].includes(p.role))roster.set(p.identity,p)}
 updateRoster(grant.participants);
 function detach(sid){const x=remote.get(sid);if(!x)return;remote.delete(sid);try{x.release?.()}catch{}receipt('track-detached',{trackSid:sid,remoteParticipantId:x.participantId,kind:x.kind})}
 function unsubscribeAll(identity){for(const [sid,x]of remote)if(x.identity===identity)detach(sid)}
 async function refresh(){if(!active()||typeof refreshRoster!=='function')return;try{const r=await refreshRoster(context);if(active()&&r?.sessionId===grant.sessionId&&r.epoch===grant.epoch&&Array.isArray(r.participants))updateRoster(r.participants)}catch{}}
 function permitted(pub,peer){const p=roster.get(peer.identity);if(!p||p.participantId===grant.participantId)return false;const source=pub.source;return pub.kind==='audio'&&source===sdk.Track.Source.Microphone||pub.kind==='video'&&source===sdk.Track.Source.Camera&&p.role==='guest'&&p.video===true}
 function offer(pub,peer){serial=serial.then(async()=>{if(!active())return;if(!roster.has(peer.identity))await refresh();if(active()&&permitted(pub,peer))pub.setSubscribed(true)}).catch(()=>{})}
 room.on(sdk.RoomEvent.ConnectionStateChanged,state=>{if(!closed)onState({...context,connection:state})});
 room.on(sdk.RoomEvent.ParticipantConnected,p=>{receipt('participant-joined',{identity:p.identity});for(const pub of p.trackPublications?.values?.()??[])offer(pub,p)});
 room.on(sdk.RoomEvent.ParticipantDisconnected,p=>{unsubscribeAll(p.identity);receipt('participant-left',{identity:p.identity})});
 room.on(sdk.RoomEvent.TrackPublished,(pub,p)=>offer(pub,p));
 room.on(sdk.RoomEvent.TrackSubscribed,(track,pub,peer)=>{if(!active()||!permitted(pub,peer)){pub.setSubscribed(false);return}const p=roster.get(peer.identity),sid=pub.trackSid;if(remote.has(sid))return;
  try{const fn=track.kind==='audio'?attachCallAudio:attachGuestVideo;if(typeof fn!=='function'){pub.setSubscribed(false);return}
   const release=fn({track,publication:pub,participantId:p.participantId,identity:peer.identity,context,sourceClass:track.kind==='audio'?'intercom':'guest-camera',active});
   remote.set(sid,{release,participantId:p.participantId,identity:peer.identity,kind:track.kind});receipt('track-subscribed',{trackSid:sid,remoteParticipantId:p.participantId,kind:track.kind});
  }catch{pub.setSubscribed(false)}
 });
 room.on(sdk.RoomEvent.TrackUnsubscribed,(track,pub)=>detach(pub.trackSid));
 async function close(reason='explicit-close'){if(closed)return;closed=true;clearInterval(watch);
  for(const sid of [...remote.keys()])detach(sid);
  // Gate local publishing immediately, then stop only call-owned tracks.
  for(const x of [mic,cam])if(x){try{x.release?.();if(x.owned!==false)x.track.stop()}catch{}}
  for(const p of local)try{await room.localParticipant.unpublishTrack(p.track??p,false)}catch{}
  try{await room.disconnect(false)}finally{receipt('call-closed',{reason})}
 }
 room.on(sdk.RoomEvent.Disconnected,()=>{void close('media-disconnected')});
 try{
  await room.connect(grant.audio.url,grant.audio.token,{autoSubscribe:false});
  if(!active())throw Error('Call ended before capture');
  receipt('room-connected',{room:grant.audio.room,identity:grant.audio.identity});
  for(const peer of room.remoteParticipants?.values?.()??[])for(const pub of peer.trackPublications?.values?.()??[])offer(pub,peer);
  mic=await createCallMic({...context,mode,denoise:denoise===true,active});
  if(!active()||mic?.track?.kind!=='audio'||mic.track.readyState!=='live'||mic.sessionId!==grant.sessionId||mic.epoch!==grant.epoch||mic.policy!==mode)throw Error('Exact call-scoped microphone path unavailable');
  const a=await room.localParticipant.publishTrack(mic.track,{name:'intercom-audio',source:sdk.Track.Source.Microphone,stopMicTrackOnMute:false});local.push(a);receipt('local-audio-published',{trackSid:a.trackSid,sourceId:mic.sourceId,policy:mode,denoise:denoise===true});
  if(video){cam=await createGuestCamera({...context,active});if(!active()||cam?.track?.kind!=='video'||cam.track.readyState!=='live')throw Error('Guest camera unavailable');const v=await room.localParticipant.publishTrack(cam.track,{name:'intercom-guest-camera',source:sdk.Track.Source.Camera,simulcast:true});local.push(v);receipt('local-guest-video-published',{trackSid:v.trackSid})}
  watch=setInterval(()=>{if(!active())void close('accepted-call-ended')},100);watch.unref?.();
  return {room,close,refreshRoster:refresh,status:()=>({...context,active:active(),connection:room.state,remoteTracks:[...remote].map(([trackSid,x])=>({trackSid,participantId:x.participantId,kind:x.kind}))})};
 }catch(e){await close('join-failed');throw e}
}
