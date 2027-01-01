import {readFile,writeFile,rename} from 'node:fs/promises';import {join} from 'node:path';
const source=/^browser-[a-f0-9]{24}$/,uuid=/^[a-f0-9-]{36}$/;
export function createReloadBroker({state,now=Date.now}){
 const cmd=join(state,'browser-device-reload-command.json'),receipt=join(state,'browser-device-reload-receipt.json');
 async function read(p){try{return JSON.parse(await readFile(p,'utf8'))}catch{return null}}
 async function current(id){const c=await read(cmd);if(!source.test(id)||c?.sourceId!==id||!uuid.test(c.requestId||'')||!Number.isFinite(c.createdAt)||now()-c.createdAt>120000||now()<c.createdAt-1000)return null;return c}
 return {
  async poll(id){const c=await current(id),r=await read(receipt);if(!c||r?.requestId===c.requestId)return null;return {requestId:c.requestId,createdAt:c.createdAt}},
  async ack(id,requestId,phase){const c=await current(id),prior=await read(receipt);if(!c||c.requestId!==requestId||!['accepted','reconnected'].includes(phase)||phase==='reconnected'&&(prior?.requestId!==requestId||prior.phase!=='accepted'))throw Error('Reload command not current');
   const value={sourceId:id,requestId,phase,receivedAt:now()},tmp=receipt+'.new';await writeFile(tmp,JSON.stringify(value),{mode:0o600});await rename(tmp,receipt);return {ok:true,type:'reload-ack',...value};
  }
 };
}
