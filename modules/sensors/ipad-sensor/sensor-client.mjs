import {sealFrame,openFrame,MAX_WIRE_BYTES} from './sensor-protocol.mjs';
export function createSensorClient({keys,ticket,url=location.origin.replace(/^http/,'ws')+'/realtime/v1?lane=housebot-sensor',WebSocketImpl=globalThis.WebSocket,onState=()=>{}}){
 let ws=null,ready=false,connecting=null,pending=new Map();
 function close(reason='Sensor disconnected'){const s=ws;ws=null;ready=false;connecting=null;s?.close();for(const p of pending.values()){clearTimeout(p.timer);p.reject(Error(reason))}pending.clear();onState('offline')}
 async function connect(){if(ready)return;if(connecting)return connecting;connecting=(async()=>{const t=await ticket();if(t.type!=='resume'||!t.viewerId||!t.credential)throw Error('Dedicated paired sensor identity required');await new Promise((resolve,reject)=>{const s=ws=new WebSocketImpl(url);s.binaryType='arraybuffer';const timer=setTimeout(()=>{close();reject(Error('Sensor admission timed out'))},12000);
 s.onopen=()=>s.send(JSON.stringify(t));s.onclose=()=>{clearTimeout(timer);if(s===ws)close();reject(Error('Sensor disconnected'))};s.onerror=()=>{clearTimeout(timer);if(s===ws)close();reject(Error('Sensor unavailable'))};
 s.onmessage=async e=>{if(s!==ws)return;try{if(typeof e.data==='string'){const m=JSON.parse(e.data);if(m.type!=='ready')throw Error('Sensor admission refused');ready=true;clearTimeout(timer);onState('connected');resolve();return}
 const {id,meta}=await openFrame(keys,e.data,'response','pc');const p=pending.get(id);if(!p)return;pending.delete(id);clearTimeout(p.timer);if(meta.ok!==true)p.reject(Error(meta.error||'Sensor packet refused'));else p.resolve(meta);
 }catch(err){clearTimeout(timer);close();reject(err)}}});})();try{await connecting}finally{connecting=null}}
 async function request(meta,body=new Uint8Array(),id=crypto.randomUUID()){if(!ready)await connect();if(pending.size>=8||!ws||ws.bufferedAmount>2*MAX_WIRE_BYTES)throw Error('Sensor backpressure; retain or explicitly record dropped capture');if(pending.has(id))throw Error('Duplicate pending correlation');const frame=await sealFrame(keys,id,'request',meta,body);if(!ready||!ws||pending.size>=8||ws.bufferedAmount>2*MAX_WIRE_BYTES)throw Error('Sensor backpressure');return new Promise((resolve,reject)=>{const timer=setTimeout(()=>{pending.delete(id);reject(Error('Sensor receipt timed out'))},20000);pending.set(id,{resolve,reject,timer});ws.send(frame)})}
 return {connect,register:capabilities=>request({type:'register',capabilities}),sendSample:(meta,body,id)=>request({...meta,type:'sample'},body,id),close,get ready(){return ready}};
}

