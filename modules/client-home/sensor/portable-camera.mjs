const validKey=/^[a-z][a-z0-9-]{0,31}$/;
export function videoChoices(devices=[]){
 const found=devices.filter(d=>d.kind==='videoinput'&&typeof d.deviceId==='string'&&d.deviceId);
 return [{id:'default',label:'Default camera',constraints:{width:{ideal:1280},height:{ideal:720},frameRate:{ideal:30}}},...found.map((d,i)=>({id:d.deviceId,label:d.label||'Camera '+(i+1),constraints:{deviceId:{exact:d.deviceId},width:{ideal:1280},height:{ideal:720},frameRate:{ideal:30}}}))];
}
// The local salted identity map is private to this app. Never publish raw browser deviceId.
export function sourceKey(kind,deviceId,keys={},uuid=()=>crypto.randomUUID()){
 if(!['camera','microphone'].includes(kind)||typeof deviceId!=='string'||!deviceId)throw Error('Unknown capture identity');
 const id=kind+':'+deviceId;
 if(validKey.test(keys[id]||''))return {key:keys[id],keys};
 const key=kind+'-'+uuid().replaceAll('-','').slice(0,18).toLowerCase();
 if(!validKey.test(key)||Object.values(keys).includes(key))throw Error('Could not allocate a unique source key');
 return {key,keys:{...keys,[id]:key}};
}
export function videoReceipt(stats){
 const inbound=stats?.inboundVideo;
 return Boolean(stats?.ok===true&&stats?.sourceId&&stats?.epoch&&inbound?.ready===true&&Number.isSafeInteger(inbound?.framesDecoded)&&inbound.framesDecoded>0&&Number.isFinite(inbound.receivedAtMs));
}
// Stateless choice; unsupported live transport must remain explicitly labelled sampled.
export function encodedVideoReceipt(stats){const inbound=stats?.inboundVideo;return stats?.ok===true&&Boolean(stats?.sourceId&&stats?.epoch)&&inbound?.ready===true&&inbound?.continuousDecodeCalls===0&&Number.isSafeInteger(inbound?.packetsReceived)&&inbound.packetsReceived>0&&Number.isFinite(inbound?.receivedAtMs)} 
export function cameraTransport(capabilities){
 return capabilities?.webRtcVideo===true?'webrtc':'sampled-jpeg';
}
export async function openVideoPublisher({track,sourceId,epoch,signal,makePeer=cfg=>new RTCPeerConnection(cfg),iceTimeout=5000,encodedOnly=false,maxBitrate=800000,maxFramerate=30}){
 if(track?.kind!=='video'||track.readyState!=='live'||!sourceId||!epoch||typeof signal!=='function')throw Error('A live, consented camera and registered source are required');
 // No third-party STUN/TURN is inferred. Only receiver-provided ICE may be used after approval.
 const peer=makePeer({iceServers:[]}); let closed=false;
 async function close(){if(closed)return;closed=true;peer.close();try{await signal({type:'video-stop',sourceId,epoch})}catch{}}
 async function gathered(){
  if(peer.iceGatheringState==='complete')return;
  await new Promise((resolve,reject)=>{const timer=setTimeout(()=>{peer.removeEventListener('icegatheringstatechange',change);reject(Error('ICE gathering unfinished'))},iceTimeout);function change(){if(peer.iceGatheringState==='complete'){clearTimeout(timer);peer.removeEventListener('icegatheringstatechange',change);resolve()}}peer.addEventListener('icegatheringstatechange',change);change()});
 }
 try{
  const tx=peer.addTransceiver(track,{direction:'sendonly'});await peer.setLocalDescription(await peer.createOffer());await gathered();if(encodedOnly){const p=tx.sender.getParameters();if(p.encodings?.length){p.encodings[0].maxBitrate=maxBitrate;p.encodings[0].maxFramerate=maxFramerate;await tx.sender.setParameters(p)}}
  const offer=peer.localDescription;if(offer?.type!=='offer'||!offer.sdp)throw Error('Invalid local offer');
  // signal MUST be the existing owner-bound authenticated E2E sensor control channel.
  const answer=await signal({type:'video-offer',sourceId,epoch,sdp:offer.sdp});
  if(answer?.ok!==true||answer.sourceId!==sourceId||answer.epoch!==epoch||answer.type!=='video-answer'||typeof answer.sdp!=='string')throw Error('Mismatched or unavailable video receiver');
  await peer.setRemoteDescription({type:'answer',sdp:answer.sdp});
  // The peer object is not a delivery confirmation. Receiver reports decoded frames separately.
  return {close,peer,async receipt(){const r=await signal({type:'video-status',sourceId,epoch});return {...r,live:r?.sourceId===sourceId&&r?.epoch===epoch&&(encodedOnly?encodedVideoReceipt(r):videoReceipt(r))}}};
 }catch(error){await close();throw error}
}

