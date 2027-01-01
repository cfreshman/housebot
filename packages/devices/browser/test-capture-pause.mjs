import {capturePause} from './capture-pause.mjs';
import {mkdtemp,writeFile,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';import {join} from 'node:path';import assert from 'node:assert/strict';
const state=await mkdtemp(join(tmpdir(),'hb-pause-'));
try{
 const id='browser-'+ 'a'.repeat(24),other='browser-'+ 'b'.repeat(24),requestId='12345678-1234-1234-1234-123456789abc',now=1798638800000,body=Buffer.alloc(0);
 const command={sourceId:id,requestId,operation:'pause',createdAt:now};
 await writeFile(join(state,'browser-capture-pause-command.json'),JSON.stringify(command));
 const handle=capturePause(async(v,m)=>v==='owner-device'?{ok:true,type:'sample-receipt',sourceId:m.sourceId,epoch:m.epoch,sequence:m.sequence}:{ok:false},{state,now:()=>now});
 const sample={type:'sample',sourceId:id,epoch:'fixture',sequence:1};
 assert.equal((await handle('foreign',sample,body)).capturePause,undefined);
 assert.equal((await handle('owner-device',{...sample,sourceId:other},body)).capturePause,undefined);
 assert.deepEqual((await handle('owner-device',sample,body)).capturePause,{sourceId:id,requestId});
 const receipt={type:'capture-pause-receipt',sourceId:id,requestId,tracksLive:0,transportActive:false};
 assert.equal((await handle('foreign',receipt,body)).ok,false);
 assert.equal((await handle('owner-device',{...receipt,tracksLive:1},body)).ok,false);
 const completed=await handle('owner-device',receipt,body);assert.equal(completed.ok,true);
 assert.equal(completed.actionReceipt.actionId,requestId);assert.equal(completed.actionReceipt.phase,'completed');assert.equal(completed.actionReceipt.evidence.kind,'endpoint-report');assert.equal(completed.actionReceipt.physicalEffect.state,'unknown');
 assert.equal(JSON.parse(await readFile(join(state,'browser-capture-pause-receipt.json'))).phase,'stopped');
 assert.equal((await handle('owner-device',sample,body)).capturePause,undefined);
 console.log('PASS: exact accepted source, wrong viewer/source rejected, actual-stop receipt required, no replay');
}finally{await rm(state,{recursive:true,force:true})}
