// SDK is injected from pinned local official bundle. No web permissions requested here.
function bound(r,{role,sourceId,epoch}){if(!r?.ok||r.role!==role||r.sourceId!==sourceId||r.epoch!==epoch||!r.room||!r.token||!r.url||!r.trackName)throw Error('Mismatched LiveKit grant');return r}
export async function publish({sdk,track,role,sourceId,epoch,signal,onState=()=>{}}){
 if(!['camera-publish','surface-publish'].includes(role)||track?.kind!=='video'||track.readyState!=='live')throw Error('Existing live user-consented video required');
 const admission=bound(await signal({type:'livekit-grant',role,sourceId,epoch}),{role,sourceId,epoch});
 const room=new sdk.Room({adaptiveStream:false,dynacast:false});let closed=false,publication;
 // SDK owns reconnect; control/receipt/status polling must NOT disconnect.
 room.on(sdk.RoomEvent.ConnectionStateChanged,s=>onState({sdkState:s,sourceId,epoch}));
 async function close(){if(closed)return;closed=true;track.removeEventListener('ended',close);await room.disconnect(false)}
 try{
  await room.connect(admission.url,admission.token,{autoSubscribe:false});
  if(track.readyState!=='live')throw Error('Capture ended');
  publication=await room.localParticipant.publishTrack(track,{name:admission.trackName,source:role==='camera-publish'?sdk.Track.Source.Camera:sdk.Track.Source.ScreenShare,videoCodec:'h264',simulcast:false,stopMicTrackOnMute:false});
  track.addEventListener('ended',close,{once:true});
  return {room,publication,close,status:()=>({sourceId,epoch,connection:room.state,trackSid:publication.trackSid,readyState:track.readyState})};
 }catch(e){await close();throw e}
}
export async function subscribe({sdk,video,role,sourceId,epoch,signal,onState=()=>{},onReceipt=()=>{},now=Date.now,mono=()=>performance.now()}){
 if(!['camera-subscribe','surface-subscribe'].includes(role)||!video)throw Error('Selected video receiver required');
 const a=bound(await signal({type:'livekit-grant',role,sourceId,epoch}),{role,sourceId,epoch});
 const room=new sdk.Room({adaptiveStream:false,dynacast:false});let remote=null,closed=false,cb=null,frames=0,last=-Infinity;
 video.muted=true;video.autoplay=true;video.playsInline=true;video.style.objectFit='contain';video.style.objectPosition='center';
 function tick(t,m){if(closed)return;frames++;last=mono();if(frames===1||frames%30===0)onReceipt({sourceId,epoch,frames,width:video.videoWidth,height:video.videoHeight,mediaTime:m.mediaTime,basis:'browser-presented-frame',observedAt:now()});cb=video.requestVideoFrameCallback(tick)}
 room.on(sdk.RoomEvent.ConnectionStateChanged,s=>onState({sdkState:s,sourceId,epoch}));
 room.on(sdk.RoomEvent.TrackSubscribed,(track,pub)=>{if(closed||track.kind!=='video'||pub.trackName!==a.trackName)return;if(remote&&remote!==track)remote.detach(video);remote=track;track.attach(video);void video.play().catch(()=>{});if(cb===null&&video.requestVideoFrameCallback)cb=video.requestVideoFrameCallback(tick)});
 room.on(sdk.RoomEvent.TrackUnsubscribed,t=>{if(remote!==t)return;t.detach(video);remote=null;if(cb!==null)video.cancelVideoFrameCallback?.(cb);cb=null});
 async function close(){if(closed)return;closed=true;if(cb!==null)video.cancelVideoFrameCallback?.(cb);remote?.detach(video);video.pause();video.srcObject=null;await room.disconnect(false)}
 try {await room.connect(a.url,a.token,{autoSubscribe:true});return {room,close,status:()=>({sourceId,epoch,connection:room.state,framesPresented:frames,framesFresh:frames>0&&mono()-last<2000,width:video.videoWidth,height:video.videoHeight})}}catch(e){await close();throw e}
}
