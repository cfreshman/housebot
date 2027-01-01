import assert from 'node:assert/strict';import {randomUUID} from 'node:crypto';import {createPairedSensorLiveKitControl} from './paired-sensor-livekit-control.candidate.mjs';
let now=100000,actualEpoch=randomUUID(),sourceId='browser-'+'a'.repeat(24),epoch,issued=0,closed=0,stopped=0,receiver=null,ready=false,serverExpiry=0;
const origin='wss://fixture.invalid';
const control=createPairedSensorLiveKitControl({origin,clock:()=>now,configured:async id=>id===sourceId,lookupOwnedSource:async (viewer,id)=>viewer==='paired-fixture'&&id===sourceId?{sourceId,kind:'camera',sourceEpoch:actualEpoch,width:320,height:180,observedAt:now}:null,
 issue:async o=>{assert(!('key'in o));assert.equal(o.width,1280);issued++;epoch=randomUUID();serverExpiry=now+10000;return {epoch,url:origin+'/',room:'fixture-room',publisherIdentity:'fixture-publisher',publisherToken:'fixture-pub-token',receiverToken:'fixture-rx-token',expiresAt:now+120000,serverLease:true}},
 startReceiver:async x=>{assert.equal(x.token,'fixture-rx-token');assert.match(x.key,/^[a-zA-Z0-9_-]{43}$/);receiver=x;return x},
 renewEpoch:async x=>{assert(!('key'in x));if(now>=serverExpiry)return {allowed:false};serverExpiry=now+1500;return {allowed:true,epoch:x.epoch,sourceEpoch:x.sourceEpoch,validForMs:1500}},
 closeEpoch:async x=>{assert.equal(x.epoch,epoch);assert(!('key'in x));closed++;return {closed:true}},stopReceiver:async()=>{stopped++},
 receiverReceipt:async x=>({sourceId:x.sourceId,sourceEpoch:x.sourceEpoch,epoch:x.epoch,e2ee:true,ready,framesDecoded:ready?10:0,observedAt:now,width:320,height:180,codec:'vp8'})});
const op=(type,extra={})=>({type,sourceId,sourceEpoch:actualEpoch,width:1280,height:720,frameRate:30,...extra});
await assert.rejects(()=>control.execute('foreign',op('video-livekit-capabilities')));
await assert.rejects(()=>control.execute('foreign',op('video-livekit-open')));assert.equal(issued,0);
assert.equal((await control.execute('paired-fixture',op('video-livekit-capabilities'))).available,true);
await assert.rejects(()=>control.execute('paired-fixture',op('video-livekit-open',{sourceEpoch:randomUUID()})));
const grant=await control.execute('paired-fixture',op('video-livekit-open'));assert.equal(grant.token,'fixture-pub-token');assert(!('receiverToken'in grant));assert.equal(grant.key,receiver.key);
await assert.rejects(()=>control.execute('foreign',op('video-livekit-lease',{epoch})));
assert.equal((await control.execute('paired-fixture',op('video-livekit-status',{epoch}))).inboundVideo.ready,false);
const lease=await control.execute('paired-fixture',op('video-livekit-lease',{epoch}));assert.equal(lease.validForMs,1500);
ready=true;assert.equal((await control.execute('paired-fixture',op('video-livekit-status',{epoch}))).inboundVideo.framesDecoded,10);
now+=1501;await assert.rejects(()=>control.execute('paired-fixture',op('video-livekit-lease',{epoch})));assert.equal(closed,1);assert.equal(stopped,1);
const next=await control.execute('paired-fixture',op('video-livekit-open'));assert.notEqual(next.key,grant.key);
actualEpoch=randomUUID();await assert.rejects(()=>control.execute('paired-fixture',{...op('video-livekit-lease',{epoch:next.epoch}),sourceEpoch:next.sourceEpoch}));assert.equal(closed,2);
console.log('PASS authenticated paired source, exact sample capture epoch, owner-only receiver key, actual downstream receipt, independent lease refusal and epoch rotation');
