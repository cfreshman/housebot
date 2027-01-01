import test from 'node:test';
import assert from 'node:assert/strict';
import {generateKeyPairSync,sign} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
import {mkdtempSync,rmSync,rmdirSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {GuestStore} from '../server/guest-store.mjs';
import {guestHandler} from '../server/guest-handler.mjs';
import {createGuestOwnerPolicy} from '../server/guest-owner-policy.mjs';
import {createGuestOwnerRequester} from '../pc-publisher/guest-owner-requester.mjs';
import {createRealBroker} from '../server/real-broker.mjs';
const H='owner-test-full-home', owner='synthetic-owner',origin='https://fixture.invalid';
const key=generateKeyPairSync('ec',{namedCurve:'P-256'}), pub=key.publicKey.export({format:'jwk'}),proof=c=>sign('sha256',Buffer.from(c.signingText),{key:key.privateKey,dsaEncoding:'ieee-p1363'}).toString('base64url');
const map={op:'map.live.read',resource:'home-room',label:'Room map'}, cam={op:'camera.live.read',resource:'living',label:'Living camera'}, kiosk={op:'kiosk.live.read',resource:'kiosk-surface',label:'Kiosk view'};
const call={op:'intercom.audio.request',resource:'home-intercom',label:'Request an intercom call'};
const actual=[map,cam,kiosk];
const hour=3600000,minute=60000;
const ownerProof='fixture-owner-proof';
const rpc=(handler,route,body,authed=true)=>new Promise(resolve=>{void handler({method:'POST',headers:{origin,...(authed?{proof:ownerProof}:{})},body:{device:owner,...body}},(status,b)=>resolve({status,...JSON.parse(b)}),'/v1/housebot-guest/'+route)});
const gate=(req,data)=>req.headers.proof===ownerProof&&data.device===owner?owner:null;
const collect=async req=>Buffer.from(JSON.stringify(req.body));
const send=(res,status,b)=>res(status,b);
const accept=(s,i)=>{const c=s.claimChallenge(i.secret,pub);return s.claim(c.challengeId,proof(c))};
const execute=(s,g,op,resource=null)=>{const c=s.grantChallenge(g.grantId,op,resource);return s.execute(c.challengeId,proof(c))};

test('owner creates exact Full Trust with name, 15 minute redemption and 24h creation-anchored access; late acceptance cannot extend it',async()=>{
 let now=100*hour;const s=new GuestStore(':memory:',{now:()=>now});
 try{
  let enabled=false;const policy=createGuestOwnerPolicy({realReadCaps:actual,readyIntercomCaps:()=>enabled?[call]:[]});
  const handler=guestHandler({store:s,origin,resolveOwner:gate,collect,send,resolveOwnerCapabilities:()=>[],ownerPolicy:policy});
  assert.equal((await rpc(handler,'owner-preset-list',{},false)).status,403);
  assert.equal((await rpc(handler,'owner-invite-preset',{name:'Guest',preset:'full-trust',redeemWindowMs:15*minute,accessDurationMs:24*hour},false)).status,403);
  const p=(await rpc(handler,'owner-preset-list',{})).result[0];assert.deepEqual(p.capabilities,actual);assert.equal(p.intercomAvailable,false);assert.equal(p.roomAudio,'accepted-intercom-only');
  assert.equal((await rpc(handler,'owner-invite-preset',{name:'X',preset:'full-trust',redeemWindowMs:15*minute,accessDurationMs:24*hour,capabilities:[{op:'room.microphone.read',resource:'all'}]})).status,400);
  const invalidNames=['','   ','bad\nname'];for(const name of invalidNames)assert.equal((await rpc(handler,'owner-invite-preset',{name,preset:'full-trust',redeemWindowMs:15*minute,accessDurationMs:24*hour})).status,403);
  assert.equal((await rpc(handler,'owner-invite-preset',{name:'Guest',preset:'full-trust',redeemWindowMs:15*minute,accessDurationMs:minute})).status,403);
  const issued=(await rpc(handler,'owner-invite-preset',{name:' Partner ',preset:'full-trust',redeemWindowMs:15*minute,accessDurationMs:24*hour})).result;
  assert.equal(issued.name,'Partner'); assert.equal(issued.createdAt,100*hour);assert.equal(issued.redeemExpires,100*hour+15*minute);assert.equal(issued.accessExpires,124*hour);assert.deepEqual(issued.capabilities,actual);
  const preview=s.preview(issued.secret);assert.equal(preview.name,'Partner');assert.equal(preview.accessExpires,124*hour);assert.equal(preview.fixture,false);
  const before=(await rpc(handler,'owner-invitations',{})).result[0];assert.equal(before.state,'available');assert.equal(before.name,'Partner');assert.ok(!('secret' in before));assert.ok(!('hash' in before));
  enabled=true;now+=14*minute;const g=accept(s,issued);assert.equal(g.name,'Partner');assert.equal(g.accessExpires,124*hour);assert.equal(g.createdAt,100*hour);assert.deepEqual(g.capabilities,actual);
  assert.throws(()=>s.grantChallenge(g.grantId,'intercom.audio.request','home-intercom'));assert.throws(()=>s.grantChallenge(g.grantId,'camera.live.read','ungranted-camera'));
  assert.throws(()=>s.grantChallenge(g.grantId,'room.microphone.read','all'));assert.throws(()=>s.preview(issued.secret));
  const portal=execute(s,g,'portal');assert.equal(portal.accessExpires,124*hour);assert.equal(portal.name,'Partner');
  const after=(await rpc(handler,'owner-invitations',{})).result[0];assert.equal(after.state,'accepted');assert.equal(after.acceptedAt,100*hour+14*minute);assert.equal(after.accessExpires,124*hour);
  const next=(await rpc(handler,'owner-invite-preset',{name:'Friend',preset:'full-trust',redeemWindowMs:minute,accessDurationMs:hour})).result;assert.deepEqual(next.capabilities,[...actual,call]);
  assert.equal((await rpc(handler,'owner-invite-cancel',{inviteId:next.inviteId},false)).status,403);
  assert.equal((await rpc(handler,'owner-invite-cancel',{inviteId:next.inviteId})).result.state,'canceled');assert.throws(()=>s.preview(next.secret));
  let closed=0;s.subscribeFixture(g.grantId,cam.op,cam.resource,()=>closed++);
  now=124*hour-1000;const challenge=s.grantChallenge(g.grantId,'portal');
  now=124*hour;assert.throws(()=>s.execute(challenge.challengeId,proof(challenge)));assert.throws(()=>s.grantChallenge(g.grantId,'portal'));assert.equal(s.sweepExpired(),1);assert.equal(closed,1);assert.equal(s.sweepExpired(),0);assert.equal(closed,1);
  assert.equal(s.listInvitations(owner).find(i=>i.grantId===g.grantId).state,'expired');assert.equal(s.allows(s.d.prepare('SELECT * FROM guest WHERE id=?').get(g.grantId),cam.op,cam.resource),false);
 }finally{s.close()}
});
test('new grants cannot claim after redemption, even signed beforehand; owner revocation invalidates active streams and challenges',()=>{
 let t=10*hour;const s=new GuestStore(':memory:',{now:()=>t});
 try{
  const expired=s.issue(owner,H,actual,{ttlMs:minute,name:'Late',accessDurationMs:hour,preset:'full-trust'});const c=s.claimChallenge(expired.secret,pub);t+=minute;
  assert.throws(()=>s.claim(c.challengeId,proof(c)));assert.throws(()=>s.preview(expired.secret));
  const fresh=s.issue(owner,H,[cam,call],{ttlMs:minute,name:'Active',accessDurationMs:hour,preset:'full-trust'}),g=accept(s,fresh);
  const invalid=[];let closed=0;s.onGrantInvalidated((id,reason)=>invalid.push([id,reason]));s.subscribeFixture(g.grantId,cam.op,cam.resource,()=>closed++);
  const pending=s.grantChallenge(g.grantId,'portal');assert.throws(()=>s.revoke('another-owner',g.grantId));assert.equal(closed,0);
  assert.equal(s.revoke(owner,g.grantId).state,'revoked');assert.equal(closed,1);assert.deepEqual(invalid,[[g.grantId,'revoked']]);assert.throws(()=>s.execute(pending.challengeId,proof(pending)));assert.throws(()=>s.grantChallenge(g.grantId,'portal'));
 }finally{s.close()}
});
test('legacy persisted schema safely migrates without silently widening scopes or adding a fabricated access expiry',()=>{
 const dir=mkdtempSync(join(tmpdir(),'housebot-owner-invite-fixture-')),file=join(dir,'synthetic.sqlite');let db=new DatabaseSync(file);
 try{
  db.exec("CREATE TABLE invite(hash TEXT PRIMARY KEY, owner TEXT NOT NULL, home TEXT NOT NULL, caps TEXT NOT NULL, expires INTEGER NOT NULL, state TEXT NOT NULL, grantId TEXT); CREATE TABLE guest(id TEXT PRIMARY KEY, inviteHash TEXT NOT NULL UNIQUE, owner TEXT NOT NULL, home TEXT NOT NULL, caps TEXT NOT NULL, key TEXT NOT NULL, state TEXT NOT NULL, created INTEGER NOT NULL, decided INTEGER)");
  const caps=JSON.stringify([cam]);db.prepare("INSERT INTO invite VALUES(?,?,?,?,?,'accepted',?)").run('synthetic-hash',owner,H,caps,100,'legacy-id');db.prepare("INSERT INTO guest VALUES(?,?,?,?,?,?,'accepted',?,?)").run('legacy-id','synthetic-hash',owner,H,caps,JSON.stringify(pub),10,10);db.close();db=null;
  const s=new GuestStore(file,{now:()=>99999*hour});try{const legacy=s.d.prepare("SELECT * FROM guest WHERE id='legacy-id'").get();assert.equal(legacy.accessExpires,null);assert.equal(legacy.name,null);assert.equal(s.activeGrant(legacy),true);assert.equal(s.allows(legacy,cam.op,cam.resource),true);assert.equal(s.allows(legacy,call.op,call.resource),false);const list=s.listInvitations(owner);assert.equal(list[0].accessExpires,null);assert.equal(list[0].createdAt,null);assert.equal(list[0].state,'accepted');assert.match(list[0].inviteId,/^[a-f0-9-]{36}$/)}finally{s.close()}
  const again=new GuestStore(file);try{assert.equal(again.listInvitations(owner).length,1)}finally{again.close()}
 }finally{db?.close();for(const n of ['synthetic.sqlite','synthetic.sqlite-wal','synthetic.sqlite-shm'])rmSync(join(dir,n),{force:true});rmdirSync(dir)}
});
test('private paired publisher forwarding accepts owner app enrollment and current direct pair only, never sensor viewer or arbitrary operations',async()=>{
 let active=owner,seen=[];const authority={lookup:async id=>id==='owner-viewer'?{owner,scope:'housebot-app'}:id==='sensor'?{owner,scope:'housebot-sensor'}:null};
 const f=async(url,opt)=>{seen.push({url,header:opt.headers['x-th-key'],origin:opt.headers.origin,body:JSON.parse(opt.body)});return {ok:true,json:async()=>({ok:true,result:{created:true}})}};
 const bridge=createGuestOwnerRequester({origin,ownerCode:owner,desktopToken:'fixture-desktop-proof',authority,activeOwner:()=>active,fetchImpl:f});
 const req={op:'guest.owner.invite',input:{name:'Test',preset:'full-trust',redeemWindowMs:minute,accessDurationMs:hour,device:'spoofed'}};
 assert.equal(await bridge.handles('guest.owner.invite'),true);assert.equal(await bridge.handles('guest.owner.anything'),false);
 await assert.rejects(bridge.request(req,{viewerId:'sensor',active:()=>true}));await assert.rejects(bridge.request(req,{viewerId:'unknown',active:()=>true}));assert.equal(seen.length,0);
 assert.deepEqual(await bridge.request(req,{viewerId:'owner-viewer',active:()=>true}),{created:true});assert.equal(seen[0].body.device,owner);assert.equal(seen[0].header,'fixture-desktop-proof');assert.equal(seen[0].url,origin+'/v1/housebot-guest/owner-invite-preset');
 await bridge.request({op:'guest.owner.presets'},{active:()=>true});assert.equal(seen.length,2);
 await assert.rejects(bridge.request({op:'owner-read-poll'},{active:()=>true}));active='other';await assert.rejects(bridge.request(req,{active:()=>true}));assert.equal(seen.length,2);
});
test('real encrypted read challenge gate and active subscriptions are denied exactly at access expiry',async()=>{
 let t=10*hour;const s=new GuestStore(':memory:',{now:()=>t});const broker=createRealBroker({store:s,resolveOwner:gate,origin,collect,send,capabilities:actual,now:()=>t});try{
  const g=accept(s,s.issue(owner,H,[cam],{name:'One',preset:'full-trust',ttlMs:minute,accessDurationMs:hour}));
  const req={grantId:g.grantId,op:cam.op,resource:cam.resource,action:'snapshot',recipientKey:pub};
  const response=await rpc(broker.handle,'real-read-challenge',req,false);assert.equal(response.status,200);
  t=11*hour;const expired=await rpc(broker.handle,'real-read-challenge',req,false);assert.equal(expired.status,403);
  const cached=await rpc(broker.handle,'real-read',{challengeId:response.result.challengeId,signature:proof(response.result)},false);assert.equal(cached.status,403);
 }finally{broker.close();s.close()}
});
