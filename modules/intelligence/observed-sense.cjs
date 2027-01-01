'use strict';
// Private delivery hook. There is no MCP operation for creating a measurement
// from caller-supplied bytes. Only consume a completed, authorized bridge result.
const {execFile}=require('node:child_process');
const {promisify}=require('node:util');
const {resolve,dirname}=require('node:path');
const {environment,receiptSources}=require('./sensory-tools.cjs');
const execute=promisify(execFile);
const supported=new Set(['get_scene','sense_camera','sense_poses','sense_snapshot','sense_world']);
async function registration(cfg,tool,result,inspect,signal){
 if(!supported.has(tool)||!result||typeof result!=='object'||result.error||result.status==='unavailable')return;
 const current=async()=>{
  const value=await inspect();
  if(!Array.isArray(value?.sources))throw Error('Source metadata unavailable.');
  return value.sources.map(s=>s.name);
 };
 const before=await current();
 const local={...cfg,authorizedSources:before};
 // These five native records concern camera or map data. Grants are not
 // observations and must never add the microphone as a contributing input.
 const allowed=before;
 const entry=resolve(dirname(cfg.describeSceneScript),'sensory_workspace.py');
 const job=execute(cfg.python,['-B',entry,'--state',cfg.state,'--db',cfg.knowledgeDb,
   '--allowed-sources',JSON.stringify(allowed),'--args','-'],{
     windowsHide:true,signal,timeout:30000,maxBuffer:Infinity,env:{...environment(local),HOUSEBOT_ALLOWED_SOURCES:JSON.stringify(allowed)}});
 job.child.stdin.on('error',()=>{});
 job.child.stdin.end(JSON.stringify({operation:'register_sense',tool,result}),'utf8');
 const {stdout}=await job;
 const d=JSON.parse(stdout),receipt=d.sensoryReceipt||d;
 if(!/^[a-f0-9]{64}$/.test(receipt?.senseRequestId||''))return {unavailable:true};
 const after=await current(),permitted=after;
 const sources=receiptSources(receipt);
 if(sources.some(s=>!allowed.includes(s)||!permitted.includes(s)))return {unavailable:true};
 return {sensoryReceipt:receipt,bound:sources.filter(s=>after.includes(s))};
}
module.exports={supported,registration};
