import assert from 'node:assert/strict';
import {generateKeyPairSync,sign,randomBytes,createHash} from 'node:crypto';
import {mkdtemp} from 'node:fs/promises';import {tmpdir} from 'node:os';import {join} from 'node:path';import {pathToFileURL} from 'node:url';
import {guestFeedHandler} from '../modules/guest/owner-release/server/guest-feed.mjs';
import {GuestStore} from '../modules/guest/owner-release/server/guest-store.mjs';
import {guestHouseholdAuthority} from '../modules/guest/owner-release/server/guest-household-authority.mjs';
import {createRealBroker} from '../modules/guest/owner-release/server/real-broker.mjs';
let now=1700000000000,db=join(await mkdtemp(join(tmpdir(),'generated-guest-feed-')),'guest.sqlite');
let store=new GuestStore(db,{now:()=>now,inviteRecoveryKey:null});
const origin='https://generated.invalid',owner='generated-owner',other='generated-other',token=randomBytes(32).toString('base64url'),desktopHash=createHash('sha256').update(token).digest('base64url');
let current=owner;const auth=guestHouseholdAuthority({transportOwner:()=>current,desktopHash});
let broker=null;const handler=()=>{broker?.close();const opts={store,origin,resolveOwner:auth.resolve,collect:async req=>Buffer.from(JSON.stringify(req.payload)),send:(res,status,body)=>{res.status=status;res.body=JSON.parse(body)}};broker=createRealBroker({...opts,capabilities:[{op:'camera.live.read',resource:'generated-camera',label:'Generated camera'}]});return guestFeedHandler({...opts,canObserve:broker.canObserve})};
let handle=handler();
const route=async(name,payload,{key=null,atOrigin=origin}={})=>{let req={method:'POST',headers:{origin:atOrigin,'x-th-key':key},payload},res={};assert(await handle(req,res,'/v1/housebot-guest/'+name));return res};
const observe={op:'camera.live.read',resource:'generated-camera',label:'Generated camera'},audio={op:'intercom.audio.request',resource:'generated-audio',label:'Generated audio'};
function guest(name,caps,ownerId=owner,preset='full-trust'){
 const k=generateKeyPairSync('ec',{namedCurve:'prime256v1'}),pub=k.publicKey.export({format:'jwk'}),sig=text=>sign('sha256',Buffer.from(text),{key:k.privateKey,dsaEncoding:'ieee-p1363'}).toString('base64url');
 const i=store.issue(ownerId,'owner-test-full-home',caps,{name,preset,permanent:true}),c=store.claimChallenge(i.secret,pub),g=store.claim(c.challengeId,sig(c.signingText));return {id:g.grantId,sig};
}
const a=guest('Host label A',[observe]),b=guest('Host label B',[observe]),non=guest('No observer',[audio]),o=guest('Other owner',[observe],other);
const demoKey=generateKeyPairSync('ec',{namedCurve:'prime256v1'}),demoInvite=store.issue(owner,'demo-home',[observe]),demoClaim=store.claimChallenge(demoInvite.secret,demoKey.publicKey.export({format:'jwk'})),demoGrant=store.claim(demoClaim.challengeId,sign('sha256',Buffer.from(demoClaim.signingText),{key:demoKey.privateKey,dsaEncoding:'ieee-p1363'}).toString('base64url'));assert.equal((await route('feed-challenge',{grantId:demoGrant.grantId})).status,403);
const read=()=>route('owner-feeds',{device:current},{key:token});
async function feed(g){let q=await route('feed-challenge',{grantId:g.id});assert.equal(q.status,200);const c=q.body.result;const proof=g.sig(c.signingText);let r=await route('feed',{challengeId:c.challengeId,signature:proof});assert.equal(r.status,200);assert(r.body.result.fed&&!('label'in r.body.result));const replay=await route('feed',{challengeId:c.challengeId,signature:proof});assert.equal(replay.status,200);assert.deepEqual(replay.body.result,r.body.result);assert.equal((await route('feed',{challengeId:c.challengeId,signature:g.sig(c.signingText)})).status,403);return r.body.result}
assert.equal((await route('owner-feeds',{device:owner})).status,403);
assert.equal((await route('feed-challenge',{grantId:non.id})).status,403);
assert.equal((await route('feed-challenge',{grantId:a.id},{atOrigin:'https://wrong.invalid'})).status,403);
const t0=now;await feed(a);now+=1;await feed(b);await feed(o);now+=86400000-1;
let rows=(await read()).body.result.events;assert.equal(rows.length,2);assert.deepEqual(rows.map(x=>x.label),['Host label A','Host label B']);assert(rows[0].at===t0);now+=1;rows=(await read()).body.result.events;assert.deepEqual(rows.map(x=>x.label),['Host label B']);
let q=await route('feed-challenge',{grantId:a.id});store.revoke(owner,a.id);let c=q.body.result;assert.equal((await route('feed',{challengeId:c.challengeId,signature:a.sig(c.signingText)})).status,403);
assert.equal((await route('feed-challenge',{grantId:a.id})).status,403);
store.close();store=new GuestStore(db,{now:()=>now,inviteRecoveryKey:null});handle=handler();assert.deepEqual((await read()).body.result.events.map(x=>x.label),['Host label B']);store.close();
console.log('PASS actual GuestStore signed feed, replay+revocation+nonobserver+origin+owner isolation, 24h exact cutoff/order and reopen persistence');

let catalog=[observe];store=new GuestStore(join(await mkdtemp(join(tmpdir(),'generated-call-feed-')),'guest.sqlite'),{now:()=>now,inviteRecoveryKey:null,readCatalog:()=>catalog});handle=handler();
const pk=generateKeyPairSync('ec',{namedCurve:'prime256v1'}),pub=pk.publicKey.export({format:'jwk'}),signer=t=>sign('sha256',Buffer.from(t),{key:pk.privateKey,dsaEncoding:'ieee-p1363'}).toString('base64url');
const publicLink=store.publicLinks.issue(owner,'owner-test-full-home',[audio,observe,{op:'intercom.video.request',resource:'generated-video',label:'Generated video'}],{preset:'full-caller',ttlMs:null,maxUses:null,label:'Host group label'});
const cc=store.publicLinks.claimChallenge(publicLink.secret,pub,'Untrusted caller self-name'),pc=store.publicLinks.claim(cc.challengeId,signer(cc.signingText)),pg={id:pc.grantId,sig:signer};
assert.equal((await route('feed-challenge',{grantId:pg.id})).status,403);
let accepted=true;store.setCallReadAuthority(id=>accepted&&id===pg.id?'generated-accepted-call':null);
await feed(pg);assert.equal((await read()).body.result.events[0].label,'Host group label');
const late=await route('feed-challenge',{grantId:pg.id});accepted=false;
assert.equal((await route('feed',{challengeId:late.body.result.challengeId,signature:signer(late.body.result.signingText)})).status,403);
accepted=true;catalog=[];assert.equal((await route('feed-challenge',{grantId:pg.id})).status,403);
store.close();console.log('PASS current dynamic catalog, public caller accepted-read window, host link label (not caller self-name), call-end and removed catalog revocation');
