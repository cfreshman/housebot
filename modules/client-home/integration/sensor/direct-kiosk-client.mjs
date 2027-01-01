import{createDirectKioskReader,KIOSK_DATA_LABEL,KIOSK_CHANNEL_OPTIONS}from'./kiosk-direct-datachannel.mjs';
const op='kiosk.data.owner';
export function createDirectKioskClient({signal,PC=globalThis.RTCPeerConnection,reader=createDirectKioskReader(),clock=Date.now,mono=()=>performance.now()}){
 let active=null,closed=false,trying=null,nextAttempt=0;const req=(type,m)=>signal({type,op,...m});
 async function stop(r=active){if(!r||r.closed)return;r.closed=true;if(active===r)active=null;clearTimeout(r.deadline);clearInterval(r.timer);try{r.pc.close()}catch{};if(r.epoch)try{await req('data-direct-stop',{sourceId:r.sourceId,epoch:r.epoch})}catch{}}
 async function hostPair(pc){const stats=await pc.getStats();let p;for(const x of stats.values())if(x.type==='transport'&&x.selectedCandidatePairId)p=stats.get(x.selectedCandidatePairId);if(!p)for(const x of stats.values())if(x.type==='candidate-pair'&&x.state==='succeeded'&&x.nominated)p=x;if(!p)return false;const a=stats.get(p.localCandidateId),b=stats.get(p.remoteCandidateId);return ['host','prflx'].includes(a?.candidateType)&&b?.candidateType==='host'&&a.protocol==='udp'&&b.protocol==='udp'}
 function lease(r,x){if(closed||r.closed||active!==r||x?.allowed!==true||x.sourceId!==r.sourceId||x.epoch!==r.epoch||!Number.isFinite(x.validForMs)||x.validForMs<=0||x.validForMs>1500)return false;clearTimeout(r.deadline);r.validUntil=mono()+x.validForMs;r.deadline=setTimeout(()=>void stop(r),x.validForMs);return true}
 async function open(sourceId){if(typeof PC!=='function')return false;await stop();const r={sourceId,closed:false,epoch:null,pc:new PC({iceServers:[],iceTransportPolicy:'all'}),host:false,validUntil:0};active=r;
 try{const c=r.channel=r.pc.createDataChannel(KIOSK_DATA_LABEL,KIOSK_CHANNEL_OPTIONS);await r.pc.setLocalDescription(await r.pc.createOffer());if(r.pc.iceGatheringState!=='complete')await new Promise((resolve,reject)=>{const t=setTimeout(()=>reject(Error('Direct ICE unavailable')),3000);const check=()=>{if(r.pc.iceGatheringState==='complete'){clearTimeout(t);r.pc.removeEventListener('icegatheringstatechange',check);resolve()}};r.pc.addEventListener('icegatheringstatechange',check);check()});if(closed||r.closed)throw Error('Display closed');const g=await req('data-direct-open',{sourceId,offer:{type:'offer',sdp:r.pc.localDescription.sdp}});if(g?.transport!=='direct-webrtc-kiosk-data'||g.sourceId!==sourceId||typeof g.epoch!=='string')throw Error('Display direct unavailable');r.epoch=g.epoch;if(closed||r.closed){try{await req('data-direct-stop',{sourceId,epoch:r.epoch})}catch{}throw Error('Display closed during negotiation')}if(!lease(r,{...g,allowed:true}))throw Error('Display direct lease unavailable');
 await r.pc.setRemoteDescription(g.answer);r.timer=setInterval(()=>{if(r.renewing||r.closed)return;r.renewing=true;void req('data-direct-lease',{sourceId,epoch:r.epoch}).then(x=>{if(!lease(r,x))void stop(r)}).catch(()=>void stop(r)).finally(()=>{r.renewing=false})},500);
 const until=clock()+5000;while(!closed&&!r.closed&&clock()<until){if(c.readyState==='open'&&await hostPair(r.pc)){r.host=true;if(!reader.attach(c,{displayId:sourceId,hostPairVerified:()=>!r.closed&&active===r&&r.host&&mono()<r.validUntil}))throw Error('Display channel unavailable');r.pc.onconnectionstatechange=()=>{if(['failed','closed','disconnected'].includes(r.pc.connectionState))void stop(r)};return true}await new Promise(x=>setTimeout(x,100))}throw Error('Direct display peer unavailable')
 }catch{await stop(r);return false}
 }
 function connect(sourceId){if(closed||typeof sourceId!=='string'||active?.sourceId===sourceId&&!active.closed||trying||clock()<nextAttempt)return;trying=open(sourceId).finally(()=>{trying=null;nextAttempt=clock()+5000})}
 return{connect,next:meta=>reader.next(meta),
  get active(){return reader.active===true},
  rendered(data){const r=active;if(!r||r.closed||!r.host||r.validUntil<=mono()||r.channel?.readyState!=='open'||r.channel.bufferedAmount>0)return;
   try{r.channel.send(JSON.stringify({type:'rendered',...data}))}catch{}
  },pause(){void stop();nextAttempt=0},close(){closed=true;reader.close();void stop()}}
}


