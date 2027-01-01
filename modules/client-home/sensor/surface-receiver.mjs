import {gather} from './surface-publisher.mjs';
export async function receiveSurface({displayId,sourceId,video,signal,onReceipt=()=>{},makePeer=c=>new RTCPeerConnection(c)}){
 if(!displayId||!sourceId||!video||typeof signal!=='function')throw Error('Paired display target required');
 const peer=makePeer({iceServers:[]});let session=null,closed=false,callback=null,frames=0,last=0;
 async function close(){if(closed)return;closed=true;if(callback!==null)video.cancelVideoFrameCallback?.(callback);video.pause();video.srcObject=null;peer.close();if(session)await signal({type:'surface-read-stop',sourceId,displayId,session}).catch(()=>{})}
 try{
  peer.addTransceiver('video',{direction:'recvonly'});video.muted=true;video.autoplay=true;video.playsInline=true;
  peer.ontrack=e=>{if(closed||e.track.kind!=='video')return;video.srcObject=e.streams[0]||new MediaStream([e.track]);void video.play().catch(()=>{});if(video.requestVideoFrameCallback){const tick=(t,m)=>{if(closed)return;frames++;last=t;if(frames===1||frames%30===0)onReceipt({sourceId,displayId,session,frames,width:video.videoWidth,height:video.videoHeight,mediaTime:m.mediaTime,basis:'browser-presented-frame',observedAt:Date.now()});callback=video.requestVideoFrameCallback(tick)};callback=video.requestVideoFrameCallback(tick)}}
  await peer.setLocalDescription(await peer.createOffer());await gather(peer);
  const answer=await signal({type:'surface-read-offer',sourceId,displayId,sdp:peer.localDescription.sdp});
  if(!answer?.ok||answer.sourceId!==sourceId||answer.displayId!==displayId||!answer.session||typeof answer.sdp!=='string')throw Error('Display stream admission refused');
  session=answer.session;await peer.setRemoteDescription({type:'answer',sdp:answer.sdp});
  return {close,status:async()=>{const stats=await peer.getStats(),inbound=[...stats.values()].find(s=>s.type==='inbound-rtp'&&s.kind==='video');return {session,connection:peer.connectionState,framesPresented:frames,framesDecoded:inbound?.framesDecoded??0,framesFresh:frames>0&&performance.now()-last<2000,width:video.videoWidth,height:video.videoHeight,codec:stats.get(inbound?.codecId)?.mimeType??null}}}
 }catch(e){await close();throw e}
}
