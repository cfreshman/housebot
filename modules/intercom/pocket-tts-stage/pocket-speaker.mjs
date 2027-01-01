import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {homedir} from 'node:os';
const endpoint='http://127.0.0.1:17988';
export function createPocketStreamSpeaker({route='housebot-voice',fetchImpl=fetch,tokenPath=join(homedir(),'AppData','Local','OrbitLocal','pocket-tts','token')}={}){
 if(!['housebot-voice','housebot-intercom'].includes(route))throw Error('Unsupported managed voice route');
 return async ({text,id,active})=>{
  if(!active())return {state:'cancelled',started:false};
  let token;try{token=readFileSync(tokenPath,'utf8').trim();if(token.length<40)throw Error()}catch{return {state:'unavailable',started:false}}
  const request=(path,data,ms)=>fetchImpl(endpoint+path,{method:data===undefined?'GET':'POST',headers:{'Authorization':'Bearer '+token,...(data===undefined?{}:{'Content-Type':'application/json'})},...(data===undefined?{}:{body:JSON.stringify(data)}),signal:AbortSignal.timeout(ms),redirect:'error',cache:'no-store'});
  // Safe fallback before any speak request was issued, not on uncertain completion.
  try{const r=await request('/v1/status',undefined,1000);if(!r.ok)throw Error();const s=await r.json();if(s.workerConnected!==true)return {state:'unavailable',started:false};if(s.busy===true)return {state:'unconfirmed',started:true}}catch{return {state:'unavailable',started:false}}
  if(!active())return {state:'cancelled',started:false};
  let sentCancel=false;
  const watch=setInterval(()=>{if(!active()&&!sentCancel){sentCancel=true;void request('/v1/cancel',{id},1000).catch(()=>{})}},40);watch.unref?.();
  try{
   const r=await request('/v1/speak',{id,text,route},65000);if(!r.ok)throw Error();
   const v=await r.json();
   if(!v||!['delivered','cancelled','unavailable','unconfirmed','running'].includes(v.state)||typeof v.started!=='boolean')throw Error();
   if(v.state==='running')return {state:'unconfirmed',started:true};
   return v;
  }catch{return {state:'unconfirmed',started:true}}
  finally{clearInterval(watch)}
 };
}

