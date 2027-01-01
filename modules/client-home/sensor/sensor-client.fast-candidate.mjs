import {sealFrame,openFrame,MAX_WIRE_BYTES} from './sensor-protocol.mjs';
export function createSensorClient({keys,ticket,url=location.origin.replace(/^http/,'ws')+'/realtime/v1?lane=housebot-sensor',WebSocketImpl=globalThis.WebSocket,onState=()=>{}}){
 let ws=null,ready=false,connecting=null,pending=new Map(),orderedWire=Promise.resolve(),fastWire=Promise.resolve(),wireGeneration=0,fastAvailable=false;
 function close(reason='Sensor disconnected'){wireGeneration++;const s=ws;ws=null;ready=false;connecting=null;fastAvailable=false;s?.close();for(const p of pending.values()){clearTimeout(p.timer);p.reject(Error(reason))}pending.clear();onState('offline')}
 async function connect(){if(ready)return;if(connecting)return connecting;connecting=(async()=>{const t=await ticket();if(t.type!=='resume'||!t.viewerId||!t.credential)throw Error('Dedicated paired sensor identity required');await new Promise((resolve,reject)=>{const s=ws=new WebSocketImpl(url);s.binaryType='arraybuffer';const timer=setTimeout(()=>{close();reject(Error('Sensor admission timed out'))},12000);
 s.onopen=()=>s.send(JSON.stringify(t));s.onclose=()=>{clearTimeout(timer);if(s===ws)close();reject(Error('Sensor disconnected'))};s.onerror=()=>{clearTimeout(timer);if(s===ws)close();reject(Error('Sensor unavailable'))};
 s.onmessage=async e=>{if(s!==ws)return;try{if(typeof e.data==='string'){const m=JSON.parse(e.data);if(m.type!=='ready')throw Error('Sensor admission refused');ready=true;clearTimeout(timer);onState('connected');resolve();return}
 const {id,meta,body}=await openFrame(keys,e.data,'response','pc');const p=pending.get(id);if(!p)return;pending.delete(id);clearTimeout(p.timer);if(meta.ok!==true)p.reject(Error(meta.error||'Sensor packet refused'));else p.resolve(p.binary?{meta,body}:meta);
 }catch(err){clearTimeout(timer);close();reject(err)}}});})();try{await connecting}finally{connecting=null}}
 async function request(meta,body=new Uint8Array(),id=crypto.randomUUID(),binary=false,ordered=false,signal=null,fast=false){
  const generation=wireGeneration;function validate(){if((ordered||fast)&&(signal?.aborted||generation!==wireGeneration))throw Error('Sensor stream explicitly closed')}
  async function dispatch(){validate();if(fast&&(!ready||!fastAvailable))throw Error('Fast lane unavailable');if(!ready)await connect();validate();const deadline=Date.now()+2500;while(ordered&&ready&&ws&&(pending.size>=6||ws.bufferedAmount>2*MAX_WIRE_BYTES)&&Date.now()<deadline){validate();await new Promise(r=>setTimeout(r,25))}validate();if(pending.size>=(fast?5:8)||!ws||ws.bufferedAmount>2*MAX_WIRE_BYTES)throw Error('Sensor backpressure; retain or explicitly record dropped capture');if(pending.has(id))throw Error('Duplicate pending correlation');const frame=await sealFrame(keys,id,'request',meta,body);validate();if(!ready||!ws||pending.size>=(fast?5:8)||ws.bufferedAmount>2*MAX_WIRE_BYTES)throw Error('Sensor backpressure');const ack=new Promise((resolve,reject)=>{const timer=setTimeout(()=>{pending.delete(id);reject(Error('Sensor receipt timed out'))},fast?500:20000);pending.set(id,{resolve,reject,timer,binary});ws.send(frame)});return {ack}}
  if(fast){const turn=fastWire.then(dispatch);fastWire=turn.then(()=>{},()=>{});return (await turn).ack}
  if(!ordered)return (await dispatch()).ack;
  // Serialize encryption+wire dispatch, never durable ACK waiting. Thus native
  // PCM batches arrive in sequence even when multiple ACKs remain in flight.
  const turn=orderedWire.then(dispatch);orderedWire=turn.then(()=>{},()=>{});return (await turn).ack;
 }
 return {connect,kioskReloadAck:(sourceId,requestId,phase)=>request({type:'kiosk-reload-ack',sourceId,requestId,phase}),kioskSnapshot:sourceId=>request({type:'kiosk-snapshot',sourceId}),kioskReceipt:(sourceId,r)=>request({type:'kiosk-render-receipt',sourceId,...r}),kioskAsset:(sourceId,path,token,offset)=>request({type:'kiosk-asset',sourceId,path,token,offset},undefined,undefined,true),requestBinary:(meta,body,id)=>request(meta,body,id,true),register:async capabilities=>{const receipt=await request({type:'register',capabilities});fastAvailable=receipt?.audioFast===true;return receipt},sendFast:(meta,body,id)=>request({...meta,type:'audio-fast'},body,id,false,false,null,true),get fastAvailable(){return fastAvailable},sendSample:(meta,body,id)=>request({...meta,type:'sample'},body,id),sendSampleOrdered:(meta,body,id,signal)=>request({...meta,type:'sample'},body,id,false,true,signal),close,get ready(){return ready}};
}




