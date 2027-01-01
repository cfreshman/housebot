// User-requested local, append-only Housebot tool history. No new captures or hidden model reasoning.
import {readFileSync,mkdirSync,appendFileSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
const config=fileURLToPath(new URL('../work/housebot-sensing/behavior-archive-config.json',import.meta.url));
const privateKey=/^(?:reasoning|reasoning_content|thinking|analysis|chain_of_thought|authorization|api[_-]?key|password|secret|token|cookie|credential)$/i;
const cleanText=s=>s.replace(/\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{20,}|Bearer\s+[A-Za-z0-9._-]{20,})\b/g,'[credential omitted]');
function publicValue(v){if(v==null||typeof v==='number'||typeof v==='boolean')return v;if(typeof v==='string')return cleanText(v);if(Array.isArray(v))return v.map(publicValue);if(typeof v==='object'){if(['image','audio','video'].includes(v.type)&&typeof v.data==='string')return {type:v.type,mimeType:v.mimeType,note:'Exact Housebot model media is saved in its linked model-tool-call record, no duplicate inline binary.'};return Object.fromEntries(Object.entries(v).filter(([k])=>!privateKey.test(k)).map(([k,x])=>[k,publicValue(x)]))}return String(v)}
export function archivePiBehavior(profile,run,event){try{const cfg=JSON.parse(readFileSync(config,'utf8'));if(!cfg.enabled||!cfg.agents.includes(profile?.id)||typeof run!=='string')return;const day=new Date().toISOString().slice(0,10),folder=join(cfg.root,profile.id,day);mkdirSync(folder,{recursive:true});appendFileSync(join(folder,'agent-tool-calls.jsonl'),JSON.stringify({schema:1,agent:profile.id,run,model:profile.model,provider:profile.provider,effort:profile.thinking,at:new Date().toISOString(),...publicValue(event)})+'\n','utf8')}catch{}}
