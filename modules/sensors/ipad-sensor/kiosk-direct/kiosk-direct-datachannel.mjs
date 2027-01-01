import {validDataPacket} from './kiosk-data-contract.mjs';
export const KIOSK_DATA_LABEL='housebot-kiosk-data-v1';
export const KIOSK_CHANNEL_OPTIONS=Object.freeze({ordered:false,maxRetransmits:0});
// This is an adapter on an already admitted direct paired owner RTC connection.
// It does not negotiate its own peer, open any listener or consume the audio
// lease DataChannel. The host must bind the current registered display to this
// exact viewer/peer (separately from any mic authority).
export async function bindDirectKioskPublisher({channel,viewerId,sourceId,fanout,leaseActive,hostPairVerified,now=Date.now}){
 if(channel?.label!==KIOSK_DATA_LABEL||channel.ordered!==false||channel.maxRetransmits!==0||!hostPairVerified()||!leaseActive()||typeof viewerId!=='string'||typeof sourceId!=='string')throw Error('Admitted direct paired display channel required');
 let current=null,subscription=null,closed=false,heartbeat=null,lastSent=0;
 channel.bufferedAmountLowThreshold=0;
 const flush=()=>{if(closed)return;if(!leaseActive()||!hostPairVerified()){close();return}
 if(!current||channel.readyState!=='open'||channel.bufferedAmount>0)return;
 const frame=current;current=null;try{channel.send(JSON.stringify(frame));lastSent=now()}catch{close()}};
 function offer(frame){if(closed||!validDataPacket(frame,sourceId))return;current=frame;flush()}
 function close(){if(closed)return;closed=true;clearInterval(heartbeat);subscription?.close();channel.removeEventListener('open',flush);channel.removeEventListener('bufferedamountlow',flush);channel.removeEventListener('close',close);channel.removeEventListener('error',close);try{channel.close()}catch{}current=null}
 channel.addEventListener('open',flush);channel.addEventListener('bufferedamountlow',flush);channel.addEventListener('close',close);channel.addEventListener('error',close);
 try{subscription=await fanout.subscribeDirect({viewerId,sourceId,send:offer});if(closed){subscription.close();throw Error('Direct display channel closed')};heartbeat=setInterval(()=>{if(closed)return;if(!leaseActive()||!hostPairVerified()){close();return}if(now()-lastSent>=750)offer(subscription.latest());else flush()},150);heartbeat.unref?.();offer(subscription.latest());return {close}}catch(e){close();throw e}
}
export function createDirectKioskReader({clock=Date.now,waitMs=350,staleMs=1800}={}){
 let channel=null,sourceId=null,verify=null,latest=null,lastReceive=0,closed=false;const waiters=new Set();
 function notify(){for(const f of [...waiters])f()}
 const active=()=>!closed&&channel?.readyState==='open'&&verify?.()===true&&!!latest&&clock()-lastReceive<=staleMs;
 function detach(){if(channel){channel.removeEventListener('message',receive);channel.removeEventListener('close',lost);channel.removeEventListener('error',lost)}channel=null;sourceId=null;verify=null;latest=null;lastReceive=0;notify()}
 function lost(){detach()}
 function receive(e){try{if(closed||verify?.()!==true||typeof e.data!=='string'||e.data.length>4096)return;const p=JSON.parse(e.data);if(!validDataPacket(p,sourceId))return;
 // unordered unreliable channel can reorder frames. Never replay previous state.
 if(latest&&latest.epoch===p.epoch&&p.sequence<latest.sequence)return;
 if(latest&&latest.epoch!==p.epoch&&p.observedAt<latest.observedAt)return;
 latest=p;lastReceive=clock();notify()}catch{}}
 function attach(c,{displayId,hostPairVerified}){if(closed||c?.label!==KIOSK_DATA_LABEL||c.ordered!==false||c.maxRetransmits!==0||typeof displayId!=='string'||typeof hostPairVerified!=='function')return false;detach();channel=c;sourceId=displayId;verify=hostPairVerified;c.addEventListener('message',receive);c.addEventListener('close',lost);c.addEventListener('error',lost);return true}
 async function next(meta){if(!active()||meta.sourceId!==sourceId)return null;
 if(meta.epoch===latest.epoch&&meta.after>=latest.sequence)await new Promise(resolve=>{let timer;const done=()=>{clearTimeout(timer);waiters.delete(done);resolve()};waiters.add(done);timer=setTimeout(done,waitMs)});
 return active()&&meta.sourceId===sourceId?latest:null;
 }
 return {attach,next,close(){closed=true;detach()},get active(){return active()}};
}

