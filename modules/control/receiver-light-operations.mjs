import {createLightService} from './light-service.mjs'
import {readFile} from 'node:fs/promises'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
const operations=new Map([['housebot_lights_list','lights.list'],['housebot_light_get','lights.get'],['housebot_light_set','lights.set'],['housebot_lights_discover','lights.discover'],['housebot_light_sensor_exchange','lights.sensor.exchange']]);
export function createReceiverLightOperations({state,python=process.env.HOUSEBOT_TAPO_PYTHON,env,service=createLightService({tapo:python?{python,worker:fileURLToPath(new URL('./tapo-worker.py',import.meta.url)),env}:null}),readJson=async p=>JSON.parse(await readFile(p,'utf8'))}){
 function handles(op){return operations.has(op)}
 async function request(op,args,{owner,active}){
  if(!handles(op)||!active())throw Error('Current Housebot owner request required');
  if(op==='housebot_light_sensor_exchange'){
   if(!owner)throw Error('Local paired sensor publisher required');
   const {sensor,sourceId,epoch,available,power,receipt}=args;
   if(!sensor||sensor.sourceId!==sourceId||!/^browser-[a-f0-9]{24}$/.test(sourceId)||!/^sensor-[a-f0-9]{24}$/.test(sensor.deviceId)||typeof sensor.label!=='string')throw Error('Invalid paired sensor identity');
   const registry=await readJson(join(state,'browser-sensors.json'));
   if(!registry.sources?.some(r=>r.kind==='camera'&&r.id===sourceId))throw Error('Camera no longer registered');
   try{const profiles=await readJson(join(state,'sensor-display-profiles.json'));const mapped=profiles.cameras?.[sourceId]?.hostId;if(mapped&&mapped!==sensor.deviceId)throw Error('Sensor profile mismatch')}catch(e){if(e.message==='Sensor profile mismatch')throw e}
   if(!active())throw Error('Pairing changed');
   return service.request(operations.get(op),{sourceId,epoch,available,power,receipt},{active,sensor});
  }
  const {job,caller,...input}=args;
  return service.request(operations.get(op),input,{active});
 }
 return {handles,request,close:()=>service.close()};
}
