import assert from 'node:assert/strict';import {mkdtemp,rm} from 'node:fs/promises';import {tmpdir} from 'node:os';import {join} from 'node:path';import {generateKeyPairSync,sign,randomBytes,createHash} from 'node:crypto';import {GuestStore} from '../modules/guest/owner-release/server/guest-store.mjs';import {guestHandler} from '../modules/guest/owner-release/server/guest-handler.mjs';import {createGuestOwnerPolicy} from '../modules/guest/owner-release/server/guest-owner-policy.mjs';import {guestHouseholdAuthority} from '../modules/guest/owner-release/server/guest-household-authority.mjs';import {createGuestOwnerRequester} from '../modules/owner/housebot-app/guest-owner-requester.mjs';
const dir=await mkdtemp(join(tmpdir(),'invite-permissions-generated-'));let now=Date.now();const store=new GuestStore(join(dir,'state.sqlite'),{now:()=>now,inviteRecoveryKey:randomBytes(32)});
try{
const origin='https://fixture.invalid',owner='owner-generated',token=randomBytes(32).toString('base64url');
const auth=guestHouseholdAuthority({transportOwner:()=>owner,desktopHash:createHash('sha256').update(token).digest('base64url')});
const read=[{op:'map.live.read',resource:'generated-room',label:'Room'}],call=['audio','video'].map(kind=>({op:'intercom.'+kind+'.request',resource:'home-intercom',label:kind}));
const policy=createGuestOwnerPolicy({realReadCaps:read,readyIntercomCaps:()=>call});
const handler=guestHandler({store,origin,resolveOwner:auth.resolve,collect:async req=>Buffer.from(JSON.stringify(req.payload)),send:(res,status,body)=>Object.assign(res,{status,body}),ownerPolicy:policy});
const route=async(path,payload,headers={origin})=>{const out={};await handler({method:'POST',headers,payload},out,'/v1/housebot-guest/'+path);return out};
const requester=createGuestOwnerRequester({origin,ownerCode:owner,desktopToken:token,authority:{lookup:async id=>id==='owner-app'?{owner,scope:'housebot-app'}:null},activeOwner:()=>owner,fetchImpl:async(url,opt)=>{const res=await route(url.split('/').at(-1),JSON.parse(opt.body),opt.headers);return new Response(res.body,{status:res.status})}});
const ctx={viewerId:'owner-app',active:()=>true},ownerOp=(op,input)=>requester.request({op,input},ctx);
const key=()=>{const k=generateKeyPairSync('ec',{namedCurve:'prime256v1'});return {pub:k.publicKey.export({format:'jwk'}),sig:x=>sign('sha256',Buffer.from(x),{key:k.privateKey,dsaEncoding:'ieee-p1363'}).toString('base64url')}};
function claim(i,publicLink=false){const k=key(),c=publicLink?store.publicLinks.claimChallenge(i.secret,k.pub,'Generated caller'):store.claimChallenge(i.secret,k.pub);return publicLink?store.publicLinks.claim(c.challengeId,k.sig(c.signingText)):store.claim(c.challengeId,k.sig(c.signingText))}
const publicLink=await ownerOp('guest.owner.public-link-create',{preset:'full-caller',ttlMs:600000,maxUses:3,label:'Generated link',recordingEnabled:true});
const prior=claim(publicLink,true),unrelated=await ownerOp('guest.owner.public-link-create',{preset:'full-caller',ttlMs:null,maxUses:null,label:'Other link'});
const other=claim(unrelated,true);let stoppedAudio=0,stoppedVideo=0;store.subscribeFixture(prior.grantId,'intercom.audio.request','home-intercom',()=>stoppedAudio++);store.subscribeFixture(prior.grantId,'intercom.video.request','home-intercom',()=>stoppedVideo++);
const pubInput={linkId:publicLink.linkId,preset:'audio-caller',expectedPreset:'full-caller'};
await assert.rejects(()=>requester.request({op:'guest.owner.public-link-permissions',input:pubInput},{viewerId:'not-owner',active:()=>true}));
assert.equal((await route('owner-public-link-permissions',{device:owner,...pubInput})).status,403);
await assert.rejects(()=>ownerOp('guest.owner.public-link-permissions',{...pubInput,preset:'full-trust'}));
const changed=await ownerOp('guest.owner.public-link-permissions',pubInput);
assert.equal(changed.preset,'audio-caller');assert.equal(changed.uses,1);assert.equal(changed.label,publicLink.label);assert.equal(changed.expires,publicLink.expires);assert.equal(changed.recordingEnabled,true);assert.equal(store.publicLinks.copy(owner,publicLink.linkId).secret,publicLink.secret);assert.equal(stoppedVideo,1);assert.equal(stoppedAudio,0);
assert.equal(store.getGrant(prior.grantId).preset,'audio-caller');assert.equal(store.getGrant(other.grantId).preset,'full-caller');assert.equal(claim(publicLink,true).preset,'audio-caller');
await assert.rejects(()=>ownerOp('guest.owner.public-link-permissions',pubInput));
const invite=await ownerOp('guest.owner.invite',{name:'Individual',preset:'full-caller',redeemWindowMs:120000,permanent:true});const edit={inviteId:invite.inviteId,preset:'audio-caller',expectedPreset:'full-caller'};
await ownerOp('guest.owner.invite-permissions',edit);assert.equal(store.copyOwnedInvite(owner,invite.inviteId).secret,invite.secret);const direct=claim(invite); // ordinary linked guest claim
const grant=store.getGrant(direct.grantId);assert.equal(grant.preset,'audio-caller');
const second=await ownerOp('guest.owner.invite',{name:'Unrelated individual',preset:'full-caller',redeemWindowMs:120000,permanent:true});const secondGuest=claim(second);
const after=await ownerOp('guest.owner.invite-permissions',{inviteId:invite.inviteId,preset:'full-caller',expectedPreset:'audio-caller'});assert.equal(after.grantId,direct.grantId);assert.equal(store.getGrant(direct.grantId).preset,'full-caller');assert.equal(store.getGrant(secondGuest.grantId).preset,'full-caller');const list=store.listInvitations(owner);assert.equal(list.find(x=>x.inviteId===invite.inviteId).name,'Individual');assert.equal(list.find(x=>x.inviteId===invite.inviteId).permanent,true);
console.log('PASS actual generated signed public prior/future and individual before/after claim, owner request, no unrelated changes, exact secret/expiry/uses/recording, compatible subscription unchanged and removed permission closes only affected subscription');
}finally{store.close();await rm(dir,{recursive:true,force:true})}