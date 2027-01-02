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
// Standard outbound RTP and selected ICE pair numeric statistics; no addresses, identifiers or media.
export async function videoSenderStats(peer,track,sender,{maxBitrate,maxFramerate}={}){
 const out={basis:'browser-sender-getStats',track:{},source:{},outbound:{},network:{},requested:{}};const number=(obj,key,target)=>{const v=obj?.[key];if(Number.isFinite(v)&&v>=0)target[key]=v};
 const settings=track.getSettings?.()||{};for(const k of ['width','height','frameRate'])number(settings,k,out.track);
 number({maxBitrate},'maxBitrate',out.requested);number({maxFramerate},'maxFramerate',out.requested);
 try{const stats=await peer.getStats();let selected=null,video=null;
 for(const s of stats.values()){if(s.type==='outbound-rtp'&&(s.kind==='video'||s.mediaType==='video')&&(!video||(s.framesEncoded||0)>(video.framesEncoded||0)))video=s;if(s.type==='transport'&&s.selectedCandidatePairId)selected=s.selectedCandidatePairId}
 if(video){for(const k of ['frameWidth','frameHeight','framesEncoded','framesSent','framesPerSecond','bytesSent','packetsSent','totalEncodeTime','timestamp','targetBitrate','framesDropped','framesDiscardedOnSend','qualityLimitationResolutionChanges','keyFramesEncoded','retransmittedPacketsSent'])number(video,k,out.outbound);if(['none','cpu','bandwidth','other'].includes(video.qualityLimitationReason))out.outbound.qualityLimitationReason=video.qualityLimitationReason;
 const source=stats.get(video.mediaSourceId);if(source?.type==='media-source'&&source.kind==='video')for(const k of ['width','height','frames','framesPerSecond','timestamp'])number(source,k,out.source);
 const remote=stats.get(video.remoteId);if(remote?.type==='remote-inbound-rtp')for(const k of ['packetsLost','fractionLost','roundTripTime','jitter'])number(remote,k,out.network);
 }
 if(selected){const pair=stats.get(selected);number(pair,'availableOutgoingBitrate',out.outbound);number(pair,'currentRoundTripTime',out.outbound)}
 }catch{}return out
}
// Prefer an already-advertised, smooth, power-efficient H.264 encoder
// for the current media dimensions, preserving every offered fallback codec.
// No browser-name or device-model special cases and no second capture.
export async function preferEfficientVideoCodec(tx,track,{maxBitrate,maxFramerate,encoders=globalThis.RTCRtpSender,decoders=globalThis.RTCRtpReceiver,mediaCapabilities=globalThis.navigator?.mediaCapabilities,timeoutMs=350}={}){
 if(typeof tx?.setCodecPreferences!=='function'||typeof mediaCapabilities?.encodingInfo!=='function')return false;
 const settings=track?.getSettings?.()||{},width=settings.width,height=settings.height,framerate=Math.min(maxFramerate||30,settings.frameRate||30),bitrate=maxBitrate||800000;
 if(!Number.isFinite(width)||!Number.isFinite(height)||width<1||height<1||!Number.isFinite(framerate)||framerate<=0)return false;
 const send=encoders?.getCapabilities?.('video')?.codecs||[],receive=decoders?.getCapabilities?.('video')?.codecs||[];
 const key=c=>[c.mimeType?.toLowerCase(),c.clockRate,c.sdpFmtpLine||''].join('|');
 const allowed=new Set(send.map(key));
 const supported=receive.filter(c=>c.mimeType?.toLowerCase()==='video/h264'&&allowed.has(key(c))&&(c.sdpFmtpLine||'').includes('packetization-mode=1'));
 if(!supported.length)return false;
 const candidates=supported.slice(0,4);
 let timer;
 try {
  const evaluations=Promise.all(candidates.map(async c=>{try{
   const info=await mediaCapabilities.encodingInfo({type:'webrtc',video:{contentType:c.mimeType+';'+c.sdpFmtpLine,width,height,bitrate,framerate}});
   return info?.supported===true&&info.smooth===true&&info.powerEfficient===true?c:null;
  }catch{return null}}));
  const results=await Promise.race([evaluations,new Promise(resolve=>{timer=setTimeout(()=>resolve([]),timeoutMs)})]);
  const preferred=results.filter(Boolean);if(!preferred.length)return false;
  const first=new Set(preferred.map(key));tx.setCodecPreferences([...preferred,...receive.filter(c=>!first.has(key(c)))]);
  return true;
 }catch{return false}finally{if(timer)clearTimeout(timer)}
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
  const tx=peer.addTransceiver(track,{direction:'sendonly'});if(encodedOnly)await preferEfficientVideoCodec(tx,track,{maxBitrate,maxFramerate});await peer.setLocalDescription(await peer.createOffer());await gathered();if(encodedOnly){const p=tx.sender.getParameters();if(p.encodings?.length){p.encodings[0].maxBitrate=maxBitrate;p.encodings[0].maxFramerate=maxFramerate;await tx.sender.setParameters(p)}}
  const offer=peer.localDescription;if(offer?.type!=='offer'||!offer.sdp)throw Error('Invalid local offer');
  // signal MUST be the existing owner-bound authenticated E2E sensor control channel.
  const answer=await signal({type:'video-offer',sourceId,epoch,sdp:offer.sdp});
  if(answer?.ok!==true||answer.sourceId!==sourceId||answer.epoch!==epoch||answer.type!=='video-answer'||typeof answer.sdp!=='string')throw Error('Mismatched or unavailable video receiver');
  await peer.setRemoteDescription({type:'answer',sdp:answer.sdp});
  // The peer object is not a delivery confirmation. Receiver reports decoded frames separately.
  let latestStats=null,statsAt=0,statsBusy=false;
  return {close,peer,async receipt(){
   if(encodedOnly&&!statsBusy){statsBusy=true;void videoSenderStats(peer,track,tx.sender,{maxBitrate,maxFramerate}).then(v=>{latestStats=v;statsAt=Date.now()}).catch(()=>{}).finally(()=>{statsBusy=false})}
   const age=Date.now()-statsAt;const senderStats=latestStats&&age>=0&&age<=5000?{...latestStats,collectionAgeMs:age}:undefined;
   const r=await signal({type:'video-status',sourceId,epoch,...(senderStats?{senderStats}:{})});return {...r,live:r?.sourceId===sourceId&&r?.epoch===epoch&&(encodedOnly?encodedVideoReceipt(r):videoReceipt(r))}}};
 }catch(error){await close();throw error}
}

