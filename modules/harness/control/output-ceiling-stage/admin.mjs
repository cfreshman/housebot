import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { parseConfig, updateConfig, digest, verifyApplied } from './output-ceiling.mjs';
// CLI uses the admin-specified owner-local staging file, not a user-facing HTTP/tool endpoint.
const [file,command,expected,arg,value]=process.argv.slice(2);
if(!file||!path.isAbsolute(file))throw Error('absolute admin config path required');
const raw=await readFile(file),current=parseConfig(JSON.parse(raw));
if(command==='status'){
 const sha256=digest(raw);
 let applied=null;
 // Optional exact read-only admin capability inventory and adapter receipt file.
 if(expected||arg){
  if(!path.isAbsolute(expected??'')||!path.isAbsolute(arg??''))throw Error('both inventory and receipt paths must be absolute');
  const devices=JSON.parse(await readFile(expected)),receipts=JSON.parse(await readFile(arg));
  if(!Array.isArray(devices)||!Array.isArray(receipts))throw Error('invalid readback records');
  applied=devices.map(e=>verifyApplied(current,e,receipts.find(r=>r.id===e.id),sha256));
 }
 console.log(JSON.stringify({desired:current,sha256,applied}));
}
else if(command==='set-default'&&expected&&/^\d+$/.test(arg??''))console.log(JSON.stringify(await updateConfig(file,expected,c=>({...c,defaultPercent:Number(arg)}))));
else if(command==='set-output'&&expected&&arg&&/^\d+$/.test(value??''))console.log(JSON.stringify(await updateConfig(file,expected,c=>({...c,outputs:{...c.outputs,[arg]:Number(value)}}))));
else throw Error('status | set-default PREIMAGE 0..100 | set-output PREIMAGE ID 0..100');

