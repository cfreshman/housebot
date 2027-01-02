import {readFile} from 'node:fs/promises'
import {join} from 'node:path'
export function createSensorLightForwarder({authority,owner,state,sourceId,hostId,forward,readJson=async p=>JSON.parse(await readFile(p,'utf8'))}){
 return async function provide(request,ctx){
  const original=owner(),viewer=ctx?.viewerId,input=request?.input??{};
  const valid=async()=>{if(!original||owner()!==original||!viewer||ctx?.active?.()!==true)return false;const grant=await authority.lookup(viewer);return grant?.scope==='housebot-sensor'&&grant.owner===original&&owner()===original&&ctx.active()===true};
  if(request?.op!=='lights.sensor.exchange'||!await valid())throw Error('Paired sensor required');
  const registry=await readJson(join(state,'browser-sensors.json'));
  const camera=registry.sources?.find(r=>r.kind==='camera'&&r.id===input.sourceId&&typeof r.key==='string'&&r.id===sourceId(viewer,r.key));
  if(!camera)throw Error('Camera source not registered to this sensor');
  const deviceId=hostId(viewer);let label='Sensor '+deviceId.slice(-5);
  try{const profile=await readJson(join(state,'sensor-display-profiles.json'));const mapped=profile.cameras?.[camera.id]?.hostId;if(mapped&&mapped!==deviceId)throw Error('Sensor profile mismatch');const l=profile.hosts?.[deviceId]?.label;if(typeof l==='string'&&l.trim())label=l}catch(e){if(e.message==='Sensor profile mismatch')throw e}
  if(!await valid())throw Error('Sensor pairing changed');
  const result=await forward({sourceId:input.sourceId,epoch:input.epoch,available:input.available,power:input.power,...(input.receipt?{receipt:input.receipt}:{}),sensor:{sourceId:camera.id,deviceId,label}});
  if(!await valid())throw Error('Sensor pairing changed');return result;
 }
}
