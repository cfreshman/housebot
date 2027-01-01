// Direct authenticated, lease-bound browser-capture PCM. The browser captures the
// sample clock; receiver arrival measures only the receiving clock, not ADC time.
import {onlinePeerClock} from './online-peer-clock.mjs';import {selectedLocalPair} from './owner-direct-audio-receiver.mjs';
export function parseOwnerPcmPacket(bytes){
 if(!(bytes instanceof ArrayBuffer)||bytes.byteLength<44||bytes.byteLength>32768+40)return null;
 const v=new DataView(bytes),captureGeneration=v.getUint32(4,true),sequence=v.getUint32(8,true),sampleTime=v.getFloat64(12,true),sampleCount=v.getUint32(20,true),sampleRate=v.getUint32(24,true),channels=v.getUint8(28),captureMonotonicMs=v.getFloat64(32,true);
 if(v.getUint32(0,true)!==0x484d5031||captureGeneration<1||!Number.isSafeInteger(sampleTime)||sampleTime<0||(sampleRate<8000||sampleRate>192000)||sampleCount<1||sampleCount>Math.ceil(sampleRate*.035)||(channels<1||channels>8)||v.getUint8(29)!==1||v.getUint16(30,true)!==0||!Number.isFinite(captureMonotonicMs)||captureMonotonicMs<0||bytes.byteLength!==40+sampleCount*channels*4)return null;
 const pcm=new Uint8Array(bytes,40);for(let i=40;i<bytes.byteLength;i+=4){const x=v.getFloat32(i,true);if(!Number.isFinite(x))return null}
 return{captureGeneration,sequence,sampleTime,sampleCount,sampleRate,channels,format:'f32le',captureMonotonicMs,pcm};
}
export function validDirectPcmSdp(x,type){if(x?.type!==type||typeof x.sdp!=='string'||x.sdp.length<20||x.sdp.length>16000||/[\u0000]/.test(x.sdp))return false;const s=x.sdp.split(/\r?\nm=/).slice(1);return s.length===1&&s[0].startsWith('application ')&&/DTLS\/SCTP|SCTP\/DTLS/i.test(s[0])}
async function gather(pc){if(pc.iceGatheringState==='complete')return;await new Promise((ok,bad)=>{const t=setTimeout(()=>{clean();bad(Error('PCM ICE gathering unavailable'))},3500),check=()=>{if(pc.iceGatheringState==='complete'){clean();ok()}},clean=()=>{clearTimeout(t);pc.removeEventListener('icegatheringstatechange',check)};pc.addEventListener('icegatheringstatechange',check);check()})}
export function createOwnerDirectPcmReceiver({sendFrame,sendFrames,onReceipt=()=>{},renewLease,clock=Date.now,mono=()=>performance.now(),PC=globalThis.RTCPeerConnection}){
 let active=null;
 async function close(reason='closed'){const r=active;if(!r||r.closed)return;r.closed=true;active=null;r.backlog.length=0;clearInterval(r.timer);clearTimeout(r.deadline);try{r.channel?.close();r.leaseChannel?.close();r.pc.close()}catch{}onReceipt({sourceId:r.g.sourceId,sourceEpoch:r.g.sourceEpoch,epoch:r.g.epoch,active:false,reason})}
 async function open(g,offer){if(active||g?.transport!=='direct-webrtc-pcm'||g.op!=='microphone.live.owner'||g.receiverOnly!==true||g.e2eeRequired!==true||g.audio!==true||g.video!==false||typeof g.publisherIdentity!=='string'||!validDirectPcmSdp(offer,'offer'))throw Error('Exact direct PCM grant required');
  const r={g,pc:new PC({iceServers:[],bundlePolicy:'max-bundle'}),closed:false,until:0,renewing:false,writing:0,backlog:[],maxQueued:0,rejected:0,decoded:0,route:null,channel:null,leaseChannel:null,last:null,receiverGeneration:0,clockPending:null,clockExchanges:[],clockLastPing:-Infinity};active=r;
  const bound={sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch};
  const eligible=()=>!r.closed&&clock()<r.until&&r.pc.connectionState==='connected'&&r.route?.hostIce===true;
  const msg=()=>({type:'owner-mic-lease-v1',allowed:!r.closed&&clock()<r.until,...bound,validForMs:Math.max(0,Math.min(1500,r.until-clock()))});
  function sendLease(){if(r.leaseChannel?.readyState==='open')try{r.leaseChannel.send(JSON.stringify(msg()))}catch{}}
  async function refresh(){if(r.closed||r.renewing)return;r.renewing=true;try{const x=await renewLease({...bound,op:g.op});if(r.closed)return;if(x?.allowed!==true||x.epoch!==g.epoch||x.sourceEpoch!==g.sourceEpoch||!Number.isFinite(x.validForMs)||x.validForMs<1||x.validForMs>1500)throw Error('Owner lease unavailable');r.until=clock()+x.validForMs;clearTimeout(r.deadline);r.deadline=setTimeout(()=>void refresh(),x.validForMs);sendLease()}catch{await close('lease-invalid')}finally{r.renewing=false}}
  async function verifyPair(){if(r.closed||r.pc.connectionState!=='connected'||r.verifyingPair)return;r.verifyingPair=true;try{const until=mono()+2000;while(!r.closed&&r.pc.connectionState==='connected'&&mono()<until){r.route=await selectedLocalPair(r.pc);if(r.route)break;await new Promise(ok=>setTimeout(ok,50))}if(r.closed)return;if(!r.route){if(r.pc.connectionState==='connected')await close('direct-host-pair-unavailable');return}onReceipt({type:'receiver-connected-awaiting-decoded',...bound,transport:g.transport,active:false,hostIce:r.route.hostIce,protocol:r.route.protocol,roundTripMs:r.route.roundTripMs})}finally{r.verifyingPair=false}}
  function packet(e){const arrival=mono(),receiverArrivalUtcMs=clock();if(!eligible())return;const x=parseOwnerPcmPacket(e.data);if(!x)return;const last=r.last;if(last&&(x.captureGeneration<last.captureGeneration||x.captureGeneration===last.captureGeneration&&(x.sequence<=last.sequence||x.sampleTime<last.sampleTime+last.sampleCount)))return;
   if(!last||x.captureGeneration!==last.captureGeneration){r.receiverGeneration++;}else if(last.sampleRate!==x.sampleRate||last.channels!==x.channels)return;
   r.last={...x,pcm:undefined};const anchors=r.clockExchanges,latest=anchors.at(-1),prior=anchors.at(-2),cadence=latest&&prior?(latest.t0+latest.t3-prior.t0-prior.t3)/2:0;const q=cadence>0?onlinePeerClock(anchors,x.captureMonotonicMs,{minAnchorSeparationMs:500,maxAgeMs:Math.min(2000,cadence)}):null;const upper=q?arrival-x.captureMonotonicMs-q.lo:NaN,lower=q?Math.max(0,arrival-x.captureMonotonicMs-q.hi):NaN;const timing=q&&Number.isFinite(upper)&&upper>=lower?{captureToReceiverUpperMs:upper,captureToReceiverLowerMs:lower,clockUncertaintyMs:q.uncertaintyMs,latencyBasis:'first-observable-capture-to-owner-browser'}:{};r.backlog.push({...x,...bound,rtcEpoch:g.epoch,publisherIdentity:g.publisherIdentity,captureStreamId:g.publisherIdentity,receiverGeneration:r.receiverGeneration,encrypted:true,transport:g.transport,encryption:'dtls-sctp-direct',clockBasis:'browser-capture-sample-clock',decodedMonotonicMs:arrival,receiverArrivalUtcMs ,...timing});
   r.maxQueued=Math.max(r.maxQueued,r.backlog.length);
   pump()
  }
  // Three page calls at most. Flush immediately and only group a burst
  // already waiting behind outstanding calls. No timer or sample trimming.
  function pump(){
   while(eligible()&&r.writing<3&&r.backlog.length){
    const items=[r.backlog.shift()];let bytes=items[0].pcm.byteLength;
    while(sendFrames&&items.length<12&&r.backlog.length&&bytes+r.backlog[0].pcm.byteLength<=49152){
     const item=r.backlog.shift();items.push(item);bytes+=item.pcm.byteLength
    }
    r.writing++;
    Promise.resolve().then(async()=>{
     if(!eligible())return [];
     return items.length===1?[await sendFrame(items[0])]:sendFrames(items)
    }).then(results=>{
     if(r.closed)return;
     let changed=false;
     for(let i=0;i<items.length;i++){
      if(results?.[i]?.accepted!==true){r.rejected++;continue}
      r.decoded+=items[i].sampleCount;changed=true
     }
     if(changed)onReceipt({type:'owner-decoded',...bound,decodedSamples:r.decoded,mediaReady:true,selected:false,transport:g.transport,hostIce:r.route.hostIce,protocol:r.route.protocol,roundTripMs:r.route.roundTripMs,maxQueued:r.maxQueued,rejected:r.rejected})
    }).catch(()=>{r.rejected+=items.length}).finally(()=>{r.writing--;pump()})
   }
  }
  r.refresh=refresh;try{await refresh();if(r.closed)throw Error('Lease unavailable');r.timer=setInterval(()=>void refresh(),350);r.pc.ontrack=()=>void close('unexpected-rtc-track');r.pc.onconnectionstatechange=()=>{if(r.pc.connectionState==='connected')void verifyPair();else if(['failed','closed'].includes(r.pc.connectionState))void close('direct-transport-ended')};
   r.pc.ondatachannel=e=>{const c=e.channel;if(c.label==='owner-mic-lease-v1'&&!r.leaseChannel&&c.ordered){r.leaseChannel=c;c.onopen=sendLease;c.onmessage=e=>{const t1=mono();if(!eligible()||typeof e.data!=='string'||e.data.length>512)return;let x;try{x=JSON.parse(e.data)}catch{return}if(x?.sourceId!==g.sourceId||x.sourceEpoch!==g.sourceEpoch||x.epoch!==g.epoch)return;if(x.type==='clock-ping'){if(!Number.isFinite(x.t0)||x.t0<0||t1-r.clockLastPing<200)return;r.clockLastPing=t1;const t2=mono();r.clockPending={t0:x.t0,t1,t2};try{c.send(JSON.stringify({type:'clock-pong',...bound,...r.clockPending}))}catch{r.clockPending=null}}else if(x.type==='clock-sample'){const p=r.clockPending;if(!p||p.t0!==x.t0||p.t1!==x.t1||p.t2!==x.t2||!Number.isFinite(x.t3)||x.t3<x.t0||x.t3-x.t0>2000||t1-p.t2>2000)return;r.clockPending=null;const lo=x.t2-x.t3,hi=x.t1-x.t0;if(hi<lo)return;r.clockExchanges.push({t0:x.t0,t1:x.t1,t2:x.t2,t3:x.t3,lo,hi,observedAt:clock()});if(r.clockExchanges.length>12)r.clockExchanges.shift();onReceipt({type:'owner-peer-clock-observation',...bound,offsetLowerMs:lo,offsetUpperMs:hi,clockUncertaintyMs:(hi-lo)/2,measurementCount:r.clockExchanges.length,latencyQualified:false})}};sendLease()}else if(c.label==='owner-mic-pcm-v1'&&!r.channel&&c.ordered===false&&c.maxRetransmits===0){r.channel=c;c.binaryType='arraybuffer';c.onmessage=packet;c.onclose=()=>void close('pcm-channel-closed')}else c.close()};
   await r.pc.setRemoteDescription(offer);await r.pc.setLocalDescription(await r.pc.createAnswer());await gather(r.pc);if(r.closed||!validDirectPcmSdp(r.pc.localDescription,'answer'))throw Error('Exact direct PCM answer unavailable');return {type:'answer',sdp:r.pc.localDescription.sdp};
  }catch(e){await close('direct-pcm-unavailable');throw e}
 }
 return{open,close,refreshLease:()=>active?.refresh?.()};
}
