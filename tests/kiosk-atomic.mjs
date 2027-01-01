// Portable atomic failure/recovery fixture, no live page or service.
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,writeFile,readFile,readdir,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {EventEmitter} from 'node:events';
import {startKioskPresentationReceipt} from '../modules/native/dot-box-tv-window/kiosk-presentation-receipt.mjs';
const delay=ms=>new Promise(r=>setTimeout(r,ms));
const dir=await mkdtemp(join(tmpdir(),'hb-kiosk-atomic-'));
const file=join(dir,'present.json');let runner;
try{
 // A non-empty directory refuses replacement on every platform.
 await mkdir(file);await writeFile(join(file,'sentinel'),'old');
 const page=new EventEmitter();page.url=()=> 'about:blank';
 let mode='foreground',clock=1000;
 runner=startKioskPresentationReceipt({page,getMode:()=>mode,filename:file,clock:()=>clock+=1000,intervalMs:25});
 await delay(160);assert.equal(await readFile(join(file,'sentinel'),'utf8'),'old');
 await runner.close();runner=null;
 assert.deepEqual(await readdir(dir),['present.json']);
 await rm(file,{recursive:true});mode='intercom';
 runner=startKioskPresentationReceipt({page,getMode:()=>mode,filename:file,clock:()=>clock+=1000,intervalMs:25});
 for(let i=0;i<50;i++){
  await delay(30);try{if(JSON.parse(await readFile(file,'utf8')).mode==='intercom')break;}catch{}
 }
 assert.equal(JSON.parse(await readFile(file,'utf8')).mode,'intercom');
 await runner.close();runner=null;
 assert.deepEqual(await readdir(dir),['present.json']);
 console.log('Atomic receipt destination preserved on failure; recovery and temp cleanup passed.');
}finally{if(runner)await runner.close();await rm(dir,{recursive:true,force:true});}
