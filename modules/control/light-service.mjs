import {createLightController} from './light-controller.mjs'
import {createLightOperations} from './light-operations.mjs'
import {createSensorLightExchange} from './sensor-light-exchange.mjs'
import {createTapoClient} from './tapo-client.mjs'
// One registry per owner receiver. The existing publisher verifies the enrolled
// sensor and its camera source before forwarding an exchange; the receiver
// does not start a second camera, a second discovery worker, or an HTTP server.
export function createLightService({tapo,controller=createLightController(),createClient=createTapoClient,now=Date.now}={}){
 let client=null,discovering=null;
 const operation=createLightOperations(controller);
 const exchange=createSensorLightExchange({controller,now,resolveSensor:async(ctx,sourceId)=>{
  const s=ctx?.sensor;
  if(ctx?.active?.()!==true||s?.sourceId!==sourceId||!/^sensor-[a-f0-9]{24}$/.test(s.deviceId)||typeof s.label!=='string'||!/^browser-[a-f0-9]{24}$/.test(sourceId))return null;
  return {deviceId:s.deviceId,label:s.label}
 }});
 function active(ctx){if(ctx?.active?.()!==true)throw Error('Current Housebot owner request required')}
 async function discover(ctx){
  active(ctx);
  if(tapo){
   if(!client)client=createClient(tapo);
   if(!discovering)discovering=client.register(controller).finally(()=>{discovering=null});
   await discovering;
  }
  active(ctx);return operation({op:'lights.list'});
 }
 async function request(op,input={},ctx){
  active(ctx);
  if(op==='lights.discover')return discover(ctx);
  if(op==='lights.sensor.exchange')return exchange.exchange(input,ctx);
  if(op==='lights.list'||op==='lights.get'||op==='lights.set'){
   const r=await operation({op,input});active(ctx);return r;
  }
  throw Error('Unknown light operation');
 }
 return {request,close(){client?.close();client=null}}
}
