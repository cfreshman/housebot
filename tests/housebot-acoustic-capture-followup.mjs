import assert from 'node:assert/strict';
import {createCaptureMusicLease} from '../tools/ui-releases/287/room-capture-music.mjs';
import {solar286,solar286Entry,captureVersion,appVersion,workerVersion} from '../tools/housebot-acoustic-capture-followup.mjs';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {solarSource,capture285} from '../tools/housebot-sun-capture-followup.mjs';
const file=p=>readFileSync(new URL('../'+p,import.meta.url),'utf8'),sha=s=>createHash('sha256').update(s).digest('hex');
const old=solarSource(file('tools/ui-releases/285/station-generic-solar.mjs'),file('packages/ui/housebot-sun-285.js.in'));
assert.equal(sha(solar286(old)),'1e883acecd51f41099b2760c3bb23efdd20101b0dda98d0120585a7f4926ad9d');
assert.equal(solar286Entry('/housebot/housebot-sun-285.js'),'/housebot/housebot-sun-286.js');
assert.equal(captureVersion("import('./room-capture-286.mjs')",286,287),"import('./room-capture-287.mjs')");
const patch=JSON.parse(file('tools/ui-releases/285/capture-patches.json'));
const p285=capture285(file('modules/client-browser/public/housebot/room-capture.mjs'),patch.capture);
const p286=capture285(p285,JSON.parse(file('tools/ui-releases/286/capture-patches.json')));
const p287=capture285(p286,JSON.parse(file('tools/ui-releases/287/capture-patches.json')));
assert.equal(sha(p286),'ac3599b70bd0d4a6b93e022620ce6473ef6ece7907cc4cc5cce8fc0856d9859c');
assert.equal(sha(p287),'a7c81d9312cbc75b9b24fa2e59cf4d1d2d5593c4b9cb1bbc5733d1b5d444b065');
assert(p287.includes("const acoustic=mic||sound||$('speakers').checked"));
assert(p287.includes('await music.pause(true)'));assert(p287.includes('await music.restore()'));
function fixture(state='playing'){
 let s={generation:'neutral',source:'spotify',id:'fixture-track',state,volume:30,position:4,repeat:false,shuffle:false,controls:{pause:true,play:true}},pending=null;
 const calls=[],waits=[];
 const request=async(op,p)=>{assert.equal(op,'home.music');calls.push(p.action);
  if(p.action==='status'){if(pending){s={...s,state:pending};pending=null}return {...s}}
  if(p.action==='pause'){assert.equal(p.source,s.source);pending='paused';return {...s,state:'loading'}}
  if(p.action==='play'){pending='playing';return {...s,state:'loading'}}
  throw Error('unexpected mock action');
 };
 const lease=createCaptureMusicLease(request,{wait:async ms=>waits.push(ms),attempts:2});
 return {lease,calls,waits,change:v=>{s={...s,...v}}};
}
let t=fixture();assert.deepEqual(await t.lease.pause(false),{state:'not-needed'});assert.deepEqual(t.calls,[]);
assert.equal((await t.lease.pause(true)).state,'paused');assert.deepEqual(t.calls,['status','pause','status']);assert.equal((await t.lease.restore()).state,'restored');assert.deepEqual(t.calls,['status','pause','status','status','play','status']);assert.equal(t.waits.length,2);
t=fixture('paused');assert.equal((await t.lease.pause(true)).state,'already-quiet');assert.equal((await t.lease.restore()).state,'not-owned');assert.deepEqual(t.calls,['status']);
t=fixture();assert.equal((await t.lease.pause(true)).state,'paused');t.change({volume:50});assert.equal((await t.lease.restore()).state,'user-changed');assert(!t.calls.includes('play'));
t=fixture();const p=t.lease.pause(true),r=t.lease.restore();assert.equal((await p).state,'paused');assert.equal((await r).state,'restored');assert.equal(t.calls.filter(x=>x==='play').length,1);
console.log('286/287 exact capture and solar history; neutral asynchronous pause/resume, canceled/user-changed, visual-only and already-quiet PASS');
