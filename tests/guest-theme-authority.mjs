import assert from 'node:assert/strict';
import {randomBytes,createHash,generateKeyPairSync,sign} from 'node:crypto';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {makeGuestHouseholdBinding,guestHouseholdAuthority} from '../modules/guest/owner-release/server/guest-household-authority.mjs';
import {GuestStore} from '../modules/guest/owner-release/server/guest-store.mjs';
import {createRealBroker} from '../modules/guest/owner-release/server/real-broker.mjs';
import {createRegisteredCameraCatalog} from '../modules/guest/owner-release/server/registered-camera-catalog.mjs';
const old='fixture-prior-owner',next='fixture-current-owner',other='fixture-independent-owner',origin='https://fixture.invalid';
const token=randomBytes(32).toString('base64url'),desktopHash=createHash('sha256').update(token).digest('base64url'),fingerprint=createHash('sha256').update('fixture-desktop-public').digest('hex');
const witness={authority:'receiver-verified-phone-replacement',previousOwner:old,currentOwner:next,deskFingerprint:fingerprint,transitionId:createHash('sha256').update('fixture-authenticated-transition').digest('hex')};
const binding=makeGuestHouseholdBinding({witness,desktopFingerprint:fingerprint,desktopHash,currentTransportOwner:next});
let current=next;const household=guestHouseholdAuthority({transportOwner:()=>current,desktopHash,binding});
assert.equal(household.owner(),old);assert.equal(household.resolve({headers:{'x-th-key':token}},{device:next}),old);assert.equal(household.resolve({headers:{'x-th-key':token}},{device:old}),null);assert.equal(household.resolve({headers:{'x-th-key':randomBytes(32).toString('base64url')}},{device:next}),null);
assert.throws(()=>guestHouseholdAuthority({transportOwner:()=>next,desktopHash:randomBytes(32).toString('base64url'),binding}));
assert.throws(()=>makeGuestHouseholdBinding({witness,desktopFingerprint:'f'.repeat(64),desktopHash,currentTransportOwner:next}));

const temp=await mkdtemp(join(tmpdir(),'guest-theme-generated-')),cap={op:'camera.live.read',resource:'living',label:'Living'},catalog=createRegisteredCameraCatalog([cap]),store=new GuestStore(join(temp,'guest.sqlite'),{inviteRecoveryKey:null,readCatalog:o=>catalog.capabilities(o),readPresentationTheme:o=>catalog.theme(o)});
function guestFor(owner,home='owner-test-full-home'){
 const key=generateKeyPairSync('ec',{namedCurve:'prime256v1'}),pub=key.publicKey.export({format:'jwk'}),sig=x=>sign('sha256',Buffer.from(x),{key:key.privateKey,dsaEncoding:'ieee-p1363'}).toString('base64url'),invite=store.issue(owner,home,[cap],{name:'Generated',preset:'full-trust',permanent:true}),c=store.claimChallenge(invite.secret,pub),grant=store.claim(c.challengeId,sig(c.signingText));
 return {pub,sig,grant,portal(){const x=store.grantChallenge(grant.grantId,'portal');return store.execute(x.challengeId,sig(x.signingText))}}
}
const a=guestFor(old),b=guestFor(other),fixture=guestFor(old,'generated-demo'),before=store.d.prepare('SELECT owner,caps,key FROM guest WHERE id=?').get(a.grant.grantId);
const broker=createRealBroker({store,resolveOwner:household.resolve,origin,collect:async req=>Buffer.from(JSON.stringify(req.payload)),send:(res,status,body)=>{res.status=status;res.body=JSON.parse(body)},capabilities:[cap],catalog});
async function route(name,payload,auth=token){const req={method:'POST',headers:{origin,'x-th-key':auth},payload},res={};await broker.handle(req,res,'/v1/housebot-guest/'+name);return res}
assert.equal(a.portal().theme,undefined);assert.equal(b.portal().theme,undefined);
async function publish(theme){
 const request=await route('real-read-challenge',{grantId:a.grant.grantId,op:cap.op,resource:cap.resource,action:'snapshot',recipientKey:a.pub});assert.equal(request.status,200);
 const pending=route('real-read',{challengeId:request.body.result.challengeId,signature:a.sig(request.body.result.signingText)});
 const r=await route('owner-read-poll',{device:next,presentationTheme:theme});assert.equal(r.status,200);const job=r.body.result.jobs[0];assert.equal(job.owner,old);assert.equal(job.grantId,a.grant.grantId);
 assert.equal((await route('owner-read-complete',{device:next,jobId:job.id,unavailable:true})).status,200);assert.equal((await pending).status,503);
}
for(const theme of [{mode:'sun',hue:null},{mode:'custom',hue:217},{mode:'fluctuating',hue:null}]){
 await publish(theme);assert.deepEqual(a.portal().theme,theme);assert.equal(b.portal().theme,undefined);assert.equal(fixture.portal().theme,undefined);assert.deepEqual(a.portal().capabilities,[cap]);
}
assert.equal((await route('owner-read-poll',{device:old,presentationTheme:{mode:'custom',hue:99}})).status,403);
assert.equal((await route('owner-read-poll',{device:next,presentationTheme:{mode:'custom',hue:99}},randomBytes(32).toString('base64url'))).status,403);
assert.equal((await route('owner-read-poll',{device:next,presentationTheme:{mode:'custom',hue:999}})).status,403);
assert.deepEqual(a.portal().theme,{mode:'fluctuating',hue:null});assert.deepEqual(store.d.prepare('SELECT owner,caps,key FROM guest WHERE id=?').get(a.grant.grantId),before);
store.revoke(old,a.grant.grantId);assert.throws(()=>a.portal());broker.close();store.close();await rm(temp,{recursive:true,force:true});
console.log('PASS actual authenticated stable-household owner poll and signed existing guest portal: three Station theme values, unrelated/fixture/revoked/old transport denied or no theme, existing caps/key/owner unchanged; no real media');
