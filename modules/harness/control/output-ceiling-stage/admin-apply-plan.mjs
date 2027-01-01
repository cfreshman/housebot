import {readFile} from 'node:fs/promises';
import {parseConfig,plan,digest,verifyApplied} from './output-ceiling.mjs';
const [configFile,inventoryFile,receiptsFile,percent,expected]=process.argv.slice(2);
const raw=await readFile(configFile),sha=digest(raw),old=parseConfig(JSON.parse(raw));
if(sha!==expected)throw Error('desired config preimage changed');
const inventory=JSON.parse(await readFile(inventoryFile)),prior=JSON.parse(await readFile(receiptsFile));
if(!Array.isArray(inventory)||!Array.isArray(prior)||inventory.some(e=>!verifyApplied(old,e,prior.find(r=>r.id===e.id),sha).verified))throw Error('current adapter receipt invalid');
const next=parseConfig({...old,defaultPercent:Number(percent)}),bytes=JSON.stringify(next,null,2)+'\n',nextSha=digest(bytes);
const targets=inventory.map(e=>{
 const a=plan(old,e),b=plan(next,e),r=prior.find(x=>x.id===e.id);
 if(!b.adapter||b.adapter!==a.adapter)throw Error('requested output cap unsupported for '+e.id);
 return {id:e.id,physicalUID:e.physicalUID,adapter:b.adapter,oldPercent:a.percent,nextPercent:b.percent,oldDb:a.db??null,nextDb:b.db??null,prior:r,next:{...r,configSha256:nextSha,appliedPercent:b.percent,appliedGain:b.appliedGain,postGainReference:b.postGainReference}};
});
console.log(JSON.stringify({oldSha:sha,nextSha,desired:bytes,targets}));
