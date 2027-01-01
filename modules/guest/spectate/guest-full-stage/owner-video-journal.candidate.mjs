import {open,readFile} from 'node:fs/promises';
const uuid=x=>typeof x==='string'&&/^[0-9a-f-]{36}$/.test(x);
// Store only owner-local opaque epoch identifiers, not keys, tokens or video.
// Append+fsync, replay closure idempotently. Corruption fails closed.
export function createOwnerVideoJournal(path){
 let queue=Promise.resolve();
 const serial=f=>{const p=queue.then(f);queue=p.catch(()=>{});return p};
 async function append(r){const f=await open(path,'a',0o600);try{await f.writeFile(JSON.stringify(r)+'\n','utf8');await f.sync()}finally{await f.close()}}
 async function load(){let text;try{text=await readFile(path,'utf8')}catch(e){if(e.code==='ENOENT')return [];throw e}if(Buffer.byteLength(text)>4_000_000)throw Error('owner epoch journal requires compaction');const live=new Map();for(const line of text.split('\n').filter(Boolean)){const r=JSON.parse(line);if(!uuid(r.epoch)||!['intent','closed'].includes(r.state))throw Error('invalid journal');if(r.state==='intent')live.set(r.epoch,r);else live.delete(r.epoch)}return [...live.values()]}
 return {intent:r=>serial(()=>{if(!uuid(r.epoch))throw Error('invalid epoch');return append({state:'intent',epoch:r.epoch})}),close:epoch=>serial(()=>{if(!uuid(epoch))throw Error('invalid epoch');return append({state:'closed',epoch})}),pending:()=>serial(load)};
}
