/* Owner-only Jarvis home locality. No new geolocation collection or exact coordinates. */
import {readFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
const sha=b=>createHash('sha256').update(b).digest('hex');
const configFile=fileURLToPath(new URL('../work/housebot-sensing/config.json',import.meta.url));
const POSTAL_SOURCE='US Census 2020 cartographic ZCTA 1:500000';
const isHash=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const json=b=>JSON.parse(b.toString('utf8').replace(/^\uFEFF/,''));
const isText=(v,n=120)=>typeof v==='string'&&v.trim().length>0&&v.length<=n&&!/[\x00-\x1f]/.test(v);
export async function configuredState({read=readFile}={}){const c=json(await read(configFile));if(typeof c.state!=='string'||!c.state)throw Error('Configured Housebot state unavailable');return resolve(c.state)}
export async function homeLocation({state,read=readFile,timeZone=Intl.DateTimeFormat().resolvedOptions().timeZone}={}){
 if(!state)try{state=await configuredState({read})}catch{return {available:false,timeZone,reason:'Home location is not configured.'}}
 try{
  const raw=await read(join(state,'station-weather.json')),cfg=json(raw);
  if(cfg.provider!=='NWS'||!isText(cfg.label)||!Number.isFinite(cfg.latitude)||Math.abs(cfg.latitude)>90||!Number.isFinite(cfg.longitude)||Math.abs(cfg.longitude)>180)return {available:false,timeZone,reason:'Home location is not configured.'};
  const label=cfg.label.trim(),parts=/^(.+),\s*([A-Z]{2})$/.exec(label);let postalCode=null,region=parts?parts[2]:null;
  try{const p=json(await read(join(state,'station-postal-area.json')));if(p.schema===1&&p.kind==='local-postal-area'&&p.source===POSTAL_SOURCE&&p.weatherConfigSha256===sha(raw)&&isHash(p.datasetSha256)&&p.approximation===true){if(p.status==='available'&&/^\d{5}$/.test(p.postalCode))postalCode=p.postalCode;if(!region&&isHash(p.stateDatasetSha256)&&typeof p.region==='string'&&/^[A-Z]{2}$/.test(p.region))region=p.region}}catch{}
  return {available:true,city:parts?parts[1].trim():label,citySource:'configured locality label',region,locality:label,postalCode,postalCodeKind:postalCode?'US Census ZCTA approximation':null,timeZone,timeZoneSource:'installation local clock',source:'configured home weather locality (not live device geolocation)',...(postalCode?{}:{postalCodeReason:'No current offline postal-area receipt for this configured location.'})};
 }catch{return {available:false,timeZone,reason:'Home location is not configured.'}}
}
export async function ownerContext({state,operation,input={},active}){
 if(typeof active!=='function'||!active())throw Error('Active paired owner required');
 if(operation!=='location'||!input||typeof input!=='object'||Array.isArray(input)||Object.keys(input).length)throw Error('Unknown owner context operation');
 const result=await homeLocation({state});if(!active())throw Error('Paired owner changed');return result;
}
