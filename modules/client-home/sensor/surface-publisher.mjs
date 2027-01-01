export async function gather(peer,timeout=8000){
 if(peer.iceGatheringState==='complete')return;
 await new Promise((resolve,reject)=>{const timer=setTimeout(()=>{peer.removeEventListener('icegatheringstatechange',check);reject(Error('ICE gathering incomplete'))},timeout);function check(){if(peer.iceGatheringState==='complete'){clearTimeout(timer);peer.removeEventListener('icegatheringstatechange',check);resolve()}}peer.addEventListener('icegatheringstatechange',check);check()})
}
export async function publishSurface({stream,signal,makePeer=c=>new RTCPeerConnection(c)}){
 const track=stream.getVideoTracks()[0];if(!track||track.readyState!=='live'||stream.getAudioTracks().length)throw Error('Expected explicitly selected video-only dedicated surface');
 const peer=makePeer({iceServers:[]});let session=null,closed=false;
 async function close(){if(closed)return;closed=true;peer.close();if(session)await signal({type:'surface-publish-stop',session}).catch(()=>{});for(const t of stream.getTracks())t.stop()}
 try{
  track.contentHint='detail';const trans=peer.addTransceiver(track,{direction:'sendonly'});
  const codecs=globalThis.RTCRtpSender?.getCapabilities?.('video')?.codecs||[];if(codecs.length&&trans.setCodecPreferences){const h264=codecs.filter(c=>c.mimeType.toLowerCase()==='video/h264');if(h264.length)trans.setCodecPreferences([...h264,...codecs.filter(c=>!h264.includes(c))])}
  await peer.setLocalDescription(await peer.createOffer());await gather(peer);
  const answer=await signal({type:'surface-publish-offer',sdp:peer.localDescription.sdp});
  if(!answer?.ok||!answer.session||typeof answer.sdp!=='string')throw Error('Surface publication rejected');
  session=answer.session;await peer.setRemoteDescription({type:'answer',sdp:answer.sdp});
  track.addEventListener('ended',()=>void close(),{once:true});
  return {close,async status(){const stats=await peer.getStats(),out=[...stats.values()].find(s=>s.type==='outbound-rtp'&&s.kind==='video');return {session,connection:peer.connectionState,width:track.getSettings().width,height:track.getSettings().height,framesEncoded:out?.framesEncoded??0,bytesSent:out?.bytesSent??0,encoderImplementation:out?.encoderImplementation??null,qualityLimitationReason:out?.qualityLimitationReason??null}}}
 }catch(e){await close();throw e}
}
