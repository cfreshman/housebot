import assert from 'node:assert/strict';import {EventEmitter} from 'node:events';import {resolve} from 'node:path';import {createOwnerBrowserSdkReceiver} from './owner-browser-sdk-receiver.candidate.mjs';
let now=100000,child,written='';
const rx=createOwnerBrowserSdkReceiver({executable:resolve('fixture-core-only-exe'),dllDirs:[],origin:'wss://fixture.invalid',clock:()=>now,spawnChild:(exe,args,opts)=>{
 assert.equal(opts.shell,false);assert.deepEqual(args,[]);child=new EventEmitter();child.stdout=new EventEmitter();child.stdout.setEncoding=()=>{};child.stderr={resume(){}};child.stdin=new EventEmitter();child.stdin.write=x=>{written=x;queueMicrotask(()=>child.stdout.emit('data','RECEIVER_READY\n'));};child.stdin.end=()=>queueMicrotask(()=>child.emit('exit',0));child.kill=()=>child.emit('exit',1);return child;
}});
const input={url:'wss://fixture.invalid',token:'fixture-token',key:'fixture-key',publisherIdentity:'fixture-publisher',sourceId:'fixture-source',sourceEpoch:'fixture-source-epoch',epoch:'fixture-publisher-epoch',requestedWidth:640,requestedHeight:360,requestedFrameRate:30};
const s=await rx.startReceiver(input);assert.match(written,/fixture-publisher/);assert.equal(await rx.receiverReceipt(s),null);
child.stdout.emit('data','DECODED 1 320 180 h264 1000000\n');assert.equal((await rx.receiverReceipt(s)).fullRate,false);
child.stdout.emit('data','DECODED 15 640 360 h264 1500000\n');assert.equal((await rx.receiverReceipt(s)).fullRate,false);
child.stdout.emit('data','DECODED 30 640 360 h264 2000000\n');let r=await rx.receiverReceipt(s);assert.equal(r.fullRate,true);assert.equal(r.decodedFps,30);assert.equal(r.sourceEpoch,input.sourceEpoch);
now+=5001;assert.equal(await rx.receiverReceipt(s),null);await rx.stopReceiver(s);assert.equal(s.closed,true);
console.log('PASS private receiver input, connect is not decoded readiness, initial low layer not full rate, actual dimension/rate receipt, stale and exact stop');
