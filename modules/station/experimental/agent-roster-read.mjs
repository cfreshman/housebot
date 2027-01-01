import {activePortraits} from './agent-portraits-read.mjs';
import {readSelectedCloudAgent} from './housebot-cloud-selection.mjs';
/** Fixed existing read-only local roster operation, display projection only.
    Never return request refs, links, message IDs, titles or conversation data. */
const endpoint='http://127.0.0.1:3210/api/';
const label=x=>typeof x==='string'&&/^[\p{L}\p{N}_ .:@+-]{1,64}$/u.test(x)&&!/(?:sk-|gh[pousr]_|github_pat_|bearer |[a-z0-9_-]{36,})/i.test(x)?x:null;
export async function readAgentRoster(request=fetch,readPortraits=activePortraits,readSelection=readSelectedCloudAgent){
 const selectedCloud=await readSelection();
 const p=await request(endpoint+'ping',{redirect:'error',signal:AbortSignal.timeout(2500)}),{key,app}=await p.json();
 if(!p.ok||!key||app!=='orbit-local-v1')throw Error('Roster unavailable');
 const r=await request(endpoint+'bridge',{method:'POST',redirect:'error',headers:{'Content-Type':'application/json','X-Orbit-Key':key},body:JSON.stringify({op:'agent_roster'}),signal:AbortSignal.timeout(15000)});
 if(!r.ok)throw Error('Roster unavailable');
 const raw=await r.json();if(!Array.isArray(raw))throw Error('Roster unavailable');
 const rows=[],activeKeys=[];
 for(const row of raw.slice(0,80)){
  const name=label(row?.name);if(!name)continue;
  const key=typeof row.key==='string'?row.key:'',host=label(row.host),s=label(row.status)||'Unreported';
  let state='unknown',status='Unknown';
  if(row.offline||s==='Offline'){state='offline';status='Offline'}
  else if(key.startsWith('pi/')&&row.busy===true&&s==='Working'){state='active';status='Working'}
  else if(key.startsWith('local/')&&row.busy===true&&s==='Running'){state='active';status='Running'}
  else if(key.startsWith('image/')&&row.busy===true&&row.imageActivity==='rendering'&&s==='Rendering'){state='active';status='Rendering'}
  // Codex roster busy alone means assigned, not confirmed running. A current
  // non-blocked work checkpoint explicitly reports active progress. Match it
  // against this fresh authoritative roster, never old completed requests.
  else if((key==='coordinator'||key.startsWith('worker/'))&&row.busy===true&&row.activityStale!==true&&(row.nativeStatus==='active'||Array.isArray(row.requests)&&row.requests.some(r=>r?.status==='Work in progress'))){state='active';status='Working'}
  else if((key==='coordinator'||key.startsWith('worker/'))&&row.busy===false&&Array.isArray(row.requests)&&row.requests.length){state='open';status=s}
  else if(/^(?:\d+ open requests?|Working|Rendering|Mac busy)$/.test(s)){state='open';status=s.includes('open')?s:'Assigned'}
  else if(s==='Waiting for input'){state='attention';status=s}
  else if(['No open requests','Ready','Connected','Loaded','On disk','Listening'].includes(s)){state='idle';status=s==='No open requests'?'No requests':s}
  else if(row.busy){state='open';status='In progress reported'}
  const stationModel=key.startsWith('pi/')&&row.localModel===true?(row.provider==='th-local-llama'&&row.model==='glimmer'?'glimmer':row.provider==='th-mac-neutrino'&&row.model==='neutrino-2'?'neutrino-2':null):null;const stationCloud=!!selectedCloud&&key===selectedCloud&&row.provider==='openai'&&['gpt-6.2-sol','gpt-6.1-terra','gpt-6-luna'].includes(row.model);const item={name,host,state,status,...(stationModel?{stationModel}:{}),...(stationCloud?{stationCloud:true,stationCloudModel:row.model}:{})};rows.push(item);if(state==="active")activeKeys.push({actor:key,item})
 }
 const order={active:0,attention:1,open:2,idle:3,offline:4,unknown:5};
 rows.sort((a,b)=>order[a.state]-order[b.state]||a.name.localeCompare(b.name)||String(a.host).localeCompare(String(b.host)));
 const photos=await readPortraits(activeKeys.map(x=>x.actor));for(const x of activeKeys){const photo=photos.get(x.actor);if(photo)x.item.portrait=photo;}return rows;
}

