import {KIOSK_DATA_LABEL} from './kiosk-direct-datachannel.mjs'
import {validDataPacket} from './kiosk-data-contract.mjs'

const direct='direct-webrtc-kiosk-data'
const offerOK=x=>x?.type==='offer'&&typeof x.sdp==='string'&&x.sdp.length<65536&&
 (x.sdp.match(/^m=/gm)||[]).length===1&&/^m=application \d+ UDP\/DTLS\/SCTP webrtc-datachannel\s*$/m.test(x.sdp)&&
 !/^a=candidate:.*\btyp (?!host\b)/m.test(x.sdp)
const delay=ms=>new Promise(ok=>setTimeout(ok,ms))
async function iceHost(pc){
 const stats=await pc.getStats()
 let pair
 for(const x of stats.values())if(x.type==='transport'&&x.selectedCandidatePairId)pair=stats.get(x.selectedCandidatePairId)
 if(!pair)for(const x of stats.values())if(x.type==='candidate-pair'&&x.state==='succeeded'&&x.nominated)pair=x
 if(!pair)return false
 const a=stats.get(pair.localCandidateId),b=stats.get(pair.remoteCandidateId)
 // A trickled mDNS client can be learned from its direct authenticated checks.
 return a?.candidateType==='host'&&['host','prflx'].includes(b?.candidateType)&&a.protocol==='udp'&&b.protocol==='udp'
}

export function createOwnerLocalKioskData({loadPeer=async()=> (await import('@roamhq/wrtc')).default.RTCPeerConnection,
  now=Date.now,mono=()=>performance.now(),report=()=>{}}={}){
 const sessions=new Map()
 const valid=r=>r&&!r.closed&&sessions.get(r.g.epoch)===r&&r.until>mono()
 function event(r,phase,more={}){report({at:now(),sourceId:r.g.sourceId,phase,frames:r.sent,...more})}
 function close(r,why='closed'){
  if(!r||r.closed)return
  r.closed=true;clearInterval(r.timer);clearTimeout(r.deadline);sessions.delete(r.g.epoch)
  r.pending=null;r.stamps.clear()
  try{r.dc?.close()}catch{}
  try{r.pc.close()}catch{}
  event(r,why)
 }
 function flush(r){
  if(!valid(r)||!r.host||!r.pending||r.dc?.readyState!=='open'||r.dc.bufferedAmount>0)return
  const packet=r.pending;r.pending=null
  const sentAt=now()
  try{
   r.dc.send(JSON.stringify({...packet,serverNow:sentAt}))
   r.sent++;r.last=sentAt
   r.stamps.set(packet.sequence,{sentAt,seen:packet.observedAt,sampleAt:packet.data?.sampleAt,mode:packet.mode})
   if(r.stamps.size>180)r.stamps.delete(r.stamps.keys().next().value)
   if(r.mode!==packet.mode||r.sent===1){event(r,'sending',{mode:packet.mode,host:true});r.mode=packet.mode}
  }catch{close(r,'send-failed')}
 }
 function read(r,data){
  if(!valid(r)||!r.host||typeof data!=='string'||data.length>800)return
  let m;try{m=JSON.parse(data)}catch{return}
  if(m.type!=='rendered'||m.epoch!==r.latest?.epoch||!Number.isSafeInteger(m.sequence))return
  const stamp=r.stamps.get(m.sequence);if(!stamp||stamp.mode!=='music')return
  if(!Number.isSafeInteger(m.frames)||m.frames<=0||!Number.isFinite(m.renderMs)||m.renderMs<0)return
  const t=now()
  event(r,'rendered',{mode:'music',host:true,sequence:m.sequence,renderedFrames:m.frames,
   sensorRenderMs:Math.round(m.renderMs*10)/10,sendToAckMs:t-stamp.sentAt,
   observedToAckMs:t-stamp.seen,sampleToAckMs:Number.isSafeInteger(stamp.sampleAt)?t-stamp.sampleAt:null,
   pixelChanges:Number.isSafeInteger(m.changes)?m.changes:null,visible:m.visible===true,gl:m.gl===true,
   micOff:m.micOff===true,videoWarm:m.videoWarm===true,fps:Number.isFinite(m.fps)?Math.round(m.fps*10)/10:null})
 }
 async function open(g,{offer}){
  if(g?.op!=='kiosk.data.owner'||g.transport!==direct||g.audio!==false||g.video!==false||
   g.receiverOnly!==true||g.e2eeRequired!==true||!g.sourceId||!g.epoch||!offerOK(offer))throw Error('Display-only peer required')
  const Peer=await loadPeer()
  const pc=new Peer({iceServers:[],bundlePolicy:'max-bundle'})
  const r={g,offer,pc,sent:0,closed:false,host:false,until:0,stamps:new Map(),last:0}
  sessions.set(g.epoch,r)
  pc.ondatachannel=({channel:c})=>{
   if(!valid(r)||c.label!==KIOSK_DATA_LABEL||r.dc||c.ordered!==false||c.maxRetransmits!==0){c.close();return}
   r.dc=c;c.bufferedAmountLowThreshold=0
   c.onmessage=e=>read(r,e.data);c.onclose=()=>close(r,'channel-closed')
   c.onerror=()=>close(r,'channel-error');c.onbufferedamountlow=()=>flush(r)
   const ready=async()=>{
    for(let n=0;valid(r)&&n<30;n++){
     try{if(await iceHost(pc)){r.host=true;event(r,'connected',{host:true});flush(r);return}}catch{}
     await delay(65)
    }
    close(r,'direct-ice-unavailable')
   }
   if(c.readyState==='open')void ready();else c.onopen=()=>void ready()
  }
  pc.oniceconnectionstatechange=()=>{if(['failed','disconnected','closed'].includes(pc.iceConnectionState))close(r,'ice-ended')}
  event(r,'opening')
  return r
 }
 function lease(r,x){
  if(r.closed||!x?.allowed||x.sourceId!==r.g.sourceId||x.epoch!==r.g.epoch||!Number.isFinite(x.validForMs)||!Number.isFinite(x.validUntilUtcMs)||x.validForMs<=0||x.validForMs>1500)throw Error('Display not authorized')
  const left=Math.min(x.validForMs,x.validUntilUtcMs-now())
  if(left<=0)throw Error('Display expired')
  r.until=mono()+left;clearTimeout(r.deadline);r.deadline=setTimeout(()=>close(r,'expired'),left)
 }
 async function answer(r){
  if(!valid(r))throw Error('Unregistered display')
  const pc=r.pc
  await pc.setRemoteDescription(r.offer)
  await pc.setLocalDescription(await pc.createAnswer())
  const end=mono()+3500
  while(valid(r)&&pc.iceGatheringState!=='complete'&&mono()<end)await delay(15)
  if(!valid(r)||pc.iceGatheringState!=='complete')throw Error('No direct answer')
  r.timer=setInterval(()=>{
   if(!valid(r)){close(r,'expired');return}
   if(r.latest&&now()-r.last>=650)r.pending=r.latest
   flush(r)
  },75);r.timer.unref()
  return {type:'answer',sdp:pc.localDescription.sdp}
 }
 function send(r,p){
  if(!valid(r)||!validDataPacket(p,r.g.sourceId))throw Error('Invalid display packet')
  r.pending=r.latest=p;flush(r)
 }
 return {open,lease,answer,send,close,clear(){for(const r of sessions.values())close(r)}}
}

