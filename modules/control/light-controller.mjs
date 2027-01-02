import {randomUUID} from 'node:crypto';
import {actionResult} from './action-result.mjs';

const own=(v,k)=>Object.prototype.hasOwnProperty.call(v,k);
const num=(v,lo,hi)=>Number.isFinite(v)&&v>=lo&&v<=hi;
function capabilities(value){
 if(value?.power!==true)throw Error('An actual switchable endpoint is required');
 const c={power:true};
 if(value.brightness===true)c.brightness=true;
 if(value.colorTemperature){const {minK,maxK}=value.colorTemperature;if(!num(minK,1,1e5)||!num(maxK,minK,1e5))throw Error('Invalid reported light temperature limits');c.colorTemperature={minK,maxK}}
 if(value.hueSaturation===true)c.hueSaturation=true;
 return c
}
export function lightCommand(c,value){
 if(!value||typeof value!=='object'||Array.isArray(value))throw Error('Expected a light state patch');
 const p={};
 for(const [k,v] of Object.entries(value)){
  if(k==='power'&&typeof v==='boolean')p.power=v;
  else if(k==='brightness'&&c.brightness===true&&num(v,0,100))p.brightness=v;
  else if(k==='temperatureK'&&c.colorTemperature&&num(v,c.colorTemperature.minK,c.colorTemperature.maxK))p.temperatureK=v;
  else if(k==='color'&&c.hueSaturation===true&&v&&num(v.hue,0,360)&&num(v.saturation,0,100))p.color={hue:v.hue===360?0:v.hue,saturation:v.saturation};
  else throw Error('Unsupported or invalid light property: '+k);
 }
 if(!Object.keys(p).length||own(p,'temperatureK')&&own(p,'color'))throw Error('Choose a light state and one color mode');
 if(p.brightness===0){delete p.brightness;p.power=false;}
 return p
}
function normalizedState(c,s){
 const out={power:typeof s?.power==='boolean'?s.power:null};
 if(c.brightness)out.brightness=num(s?.brightness,0,100)?s.brightness:null;
 if(c.colorTemperature)out.temperatureK=num(s?.temperatureK,c.colorTemperature.minK,c.colorTemperature.maxK)?s.temperatureK:null;
 if(c.hueSaturation)out.color=s?.color&&num(s.color.hue,0,360)&&num(s.color.saturation,0,100)?{hue:s.color.hue===360?0:s.color.hue,saturation:s.color.saturation}:null;
 return out
}
function matches(p,s){
 for(const [k,v] of Object.entries(p)){
  if(s[k]==null)return null;
  if(k==='color'){if(s.color.hue!==v.hue||s.color.saturation!==v.saturation)return false}
  else if(s[k]!==v)return false;
 }
 return true
}
// Runs behind the existing Housebot owner/device authority. No public transport,
// enrollment or access grants are created here. Providers report actual state.
export function createLightController({now=Date.now,newId=randomUUID}={}){
 const endpoints=new Map();
 function register({id,deviceId,provider,kind,label,capability,location=null,adapter}){
  if(!id||!deviceId||!provider||typeof label!=='string'||!['light','switch'].includes(kind)||typeof adapter?.read!=='function'||typeof adapter?.write!=='function')throw Error('Incomplete enrolled light endpoint');
  const old=endpoints.get(id);if(old&&(old.deviceId!==deviceId||old.provider!==provider||old.kind!==kind))throw Error('Endpoint identity changed');
  const entry={id,deviceId,provider,kind,label,capabilities:capabilities(capability),location,adapter,tail:old?.tail??Promise.resolve()};endpoints.set(id,entry);return describe(entry)
 }
 const describe=({id,deviceId,provider,kind,label,capabilities,location})=>({id,deviceId,provider,kind,label,capabilities:structuredClone(capabilities),location:structuredClone(location)});
 function get(id){const e=endpoints.get(id);if(!e)throw Error('Unknown enrolled endpoint');return e}
 async function read(id){
  const e=get(id);let r;
  try{r=await e.adapter.read()}catch{r={available:false}}
  if(endpoints.get(id)!==e)r={available:false};
  return {...describe(e),available:r?.available===true,state:normalizedState(e.capabilities,r?.available===true?r.state:null),reportedAtMs:Number.isSafeInteger(r?.reportedAtMs)?r.reportedAtMs:now(),evidenceKind:r?.available===true?'controller-readback':'none'}
 }
 function set(id,patch,{actionId=newId()}={}){
  const e=get(id),p=lightCommand(e.capabilities,patch),requestedAtMs=now();
  const task=e.tail.then(async()=>{
   let called=false;let matched=null;let state=null;let phase='unknown';let refs=[];
   try{
    if(endpoints.get(id)!==e)throw Error('Endpoint reconnected');
    const before=await read(id);
    if(!before.available)throw Error('Endpoint unavailable');
    if(endpoints.get(id)!==e)throw Error('Endpoint reconnected');if(matches(p,before.state)===true){state=before;matched=true;phase='completed'}
    else {
     called=true;const result=await e.adapter.write(p,{actionId});
     if(result?.accepted===false){phase='failed';state=await read(id)}
     else {state=await read(id);matched=endpoints.get(id)===e&&result?.accepted===true&&state.available?matches(p,state.state):null;phase=matched===true?'completed':'unknown'}
     if(typeof result?.receiptId==='string')refs=[result.receiptId];
    }
   }catch{phase=called?'unknown':'failed';state=await read(id)}
   return {endpoint:state,receipt:actionResult({actionId,capability:'light',operation:'set',target:{id,deviceId:e.deviceId},phase,requestedAtMs,reportedAtMs:now(),evidenceKind:state?.available===true?'controller-readback':'none',evidenceRefs:refs,matched})}
  });
  e.tail=task.catch(()=>{});return task
 }
 return {register,read,set,list:()=>[...endpoints.values()].map(describe)}
}
