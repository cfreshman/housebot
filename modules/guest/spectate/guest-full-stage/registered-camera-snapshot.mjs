import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {join} from 'node:path';
const id=(viewer,key)=>'browser-'+createHash('sha256').update(viewer+'\0'+key).digest('hex').slice(0,24);
// The owner-side caller supplies only the current verified housebot-sensor viewer IDs
// from the existing pairing authority. No browser request carries this declaration.
export async function registeredCameraSnapshot({state,listSensorViewers,clock=Date.now,read=async p=>JSON.parse(await readFile(p,'utf8'))}){
 const [viewers,registry,profiles]=await Promise.all([listSensorViewers(),read(join(state,'browser-sensors.json')),read(join(state,'sensor-display-profiles.json'))]);
 if(!Array.isArray(viewers)||!Array.isArray(registry?.sources)||profiles?.schema!==1)throw Error('Registered camera catalog unavailable');
 const cameras=[];
 for(const r of registry.sources){
  if(r?.kind!=='camera'||typeof r.key!=='string'||!/^camera-[a-z0-9-]{1,48}$/.test(r.key)||!/^browser-[a-f0-9]{24}$/.test(r.id)||!viewers.some(v=>r.id===id(v,r.key)))continue;
  const p=profiles.cameras?.[r.id];if(p?.hidden===true)continue;
  const label=(typeof p?.label==='string'?p.label.trim():'').slice(0,120)||'Camera';
  const observed=Date.parse(r.lastReceivedAt),now=clock(),status=Number.isFinite(observed)?r.status==='live'&&now-observed<=5000&&now-observed>=-500?'live':'stale':'registered-no-media';
  cameras.push({resource:r.id,label,status,observedAt:Number.isFinite(observed)?observed:null});
 }
 return cameras;
}