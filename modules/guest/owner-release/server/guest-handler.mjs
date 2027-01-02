// Mount only behind existing same-origin paired owner gate. No real media/actions in fixture.
export function guestHandler({store,origin,originForRequest=()=>origin,resolveOwner,collect,send,resolveOwnerCapabilities,ownerPolicy=null}){
 return async(req,res,path)=>{
  if(!path.startsWith('/v1/housebot-guest/'))return false;
  const route=path.slice('/v1/housebot-guest/'.length);
  try {
   if(req.method!=='POST'||req.headers.origin!==originForRequest(req))throw Object.assign(Error('Origin or method refused'),{status:403});
   const m=JSON.parse((await collect(req,16384)).toString());let result;
   if(route.startsWith('owner-')){
    const owner=await resolveOwner(req,m);if(!owner)throw Object.assign(Error('Owner required'),{status:403});
    if(route==='owner-preset-list'){if(!ownerPolicy)throw Object.assign(Error('Owner Guest unavailable'),{status:503});result=await ownerPolicy.list()}
    else if(route==='owner-invite-preset'){if(!ownerPolicy)throw Object.assign(Error('Owner Guest unavailable'),{status:503});const redeemWindowMs=m.redeemWindowMs===undefined?900000:m.redeemWindowMs,accessDurationMs=m.permanent===true?null:m.accessDurationMs===undefined?86400000:m.accessDurationMs,permanent=accessDurationMs===null;if(Object.keys(m).some(k=>!['device','name','preset','redeemWindowMs','accessDurationMs','permanent','accessExpiryBasis'].includes(k))||typeof m.name!=='string'||(m.permanent!==undefined&&typeof m.permanent!=='boolean')||m.permanent===true&&m.accessDurationMs!==undefined&&m.accessDurationMs!==null||m.permanent===false&&accessDurationMs===null||m.accessExpiryBasis!==undefined&&m.accessExpiryBasis!=='redemption')throw Object.assign(Error('Invalid invitation details'),{status:400});const selected=await ownerPolicy.select(m.preset);result=store.issue(owner,selected.homeId,selected.capabilities,{ttlMs:redeemWindowMs,name:m.name,accessDurationMs,preset:selected.id,permanent,accessExpiryBasis:m.accessExpiryBasis})}
    else if(route==='owner-public-link-permissions'||route==='owner-invite-permissions'){const pub=route==='owner-public-link-permissions',key=pub?'linkId':'inviteId';if(!ownerPolicy||Object.keys(m).some(k=>!['device',key,'preset','expectedPreset'].includes(k))||typeof m.expectedPreset!=='string'||typeof m.preset!=='string'||pub&&(!['full-caller','audio-caller','video-caller'].includes(m.preset)||!['full-caller','audio-caller','video-caller'].includes(m.expectedPreset)))throw Object.assign(Error('Invalid invitation permissions'),{status:400});const selected=await ownerPolicy.select(m.preset);result=pub?store.publicLinks.updatePreset(owner,m.linkId,selected,m.expectedPreset):store.updateOwnedInvitePreset(owner,m.inviteId,selected,m.expectedPreset)}
    else if(route==='owner-public-link-create'){if(!ownerPolicy||Object.keys(m).some(k=>!['device','preset','ttlMs','maxUses','label','recordingEnabled','accessDurationMs','accessExpiryBasis'].includes(k))||!['full-caller','audio-caller','video-caller'].includes(m.preset))throw Object.assign(Error('Invalid public link details'),{status:400});const selected=await ownerPolicy.select(m.preset);result=store.issuePublicLink(owner,selected.homeId,selected.capabilities,{preset:selected.id,ttlMs:m.ttlMs,maxUses:m.maxUses,label:m.label??null,recordingEnabled:m.recordingEnabled===undefined?false:m.recordingEnabled,accessDurationMs:m.accessDurationMs,accessExpiryBasis:m.accessExpiryBasis})}
    else if(route==='owner-public-links'){result=store.publicLinks.list(owner)} else if(route==='owner-public-link-recording-preference'){if(Object.keys(m).some(k=>!['device','linkId','recordingEnabled'].includes(k))||typeof m.recordingEnabled!=='boolean')throw Object.assign(Error('Invalid recording preference'),{status:400});result=store.publicLinks.recordingPreference(owner,m.linkId,m.recordingEnabled)}
    else if(route==='owner-public-link-copy'||route==='owner-public-link-revoke'){if(Object.keys(m).some(k=>!['device','linkId'].includes(k)))throw Object.assign(Error('Invalid public link action'),{status:400});result=route==='owner-public-link-copy'?store.publicLinks.copy(owner,m.linkId):store.publicLinks.revoke(owner,m.linkId)}
    else if(route==='owner-invitations')result=store.listInvitations(owner);
    else if(route==='owner-invite-copy'||route==='owner-invite-replace'){if(Object.keys(m).some(k=>!['device','inviteId'].includes(k)))throw Object.assign(Error('Invalid invitation action'),{status:400});result=route==='owner-invite-copy'?store.copyOwnedInvite(owner,m.inviteId):store.replaceOwnedInvite(owner,m.inviteId)}
    else if(route==='owner-invite-cancel')result=store.cancelOwnedInvite(owner,m.inviteId);
    else if(route==='owner-invite-rename'){if(Object.keys(m).some(k=>!['device','inviteId','name'].includes(k)))throw Object.assign(Error('Invalid guest rename'),{status:400});result=store.renameOwnedInvite(owner,m.inviteId,m.name)}
    else if(route==='owner-invite'){const selected=await resolveOwnerCapabilities(owner,m.homeId,m.capabilities);result=store.issue(owner,m.homeId,selected)}
    else if(route==='owner-recording-preference'){if(Object.keys(m).some(k=>!['device','grantId','recordingEnabled'].includes(k))||typeof m.recordingEnabled!=='boolean')throw Object.assign(Error('Invalid recording preference'),{status:400});result=store.setRecordingPreference(owner,m.grantId,m.recordingEnabled)}
    else if(route==='owner-revoke')result=store.revoke(owner,m.grantId);
    else if(route==='owner-list')result=store.list(owner);else if(route==='owner-intercom-list')result=store.intercomList(owner);else if(route==='owner-intercom-decision')result=store.intercomDecision(owner,m.callId,m.decision,m.cameraResource??null);else throw Object.assign(Error('Not found'),{status:404})
   }else if(route==='public-preview')result=store.publicLinks.preview(m.secret);
   else if(route==='public-claim-challenge')result=store.publicLinks.claimChallenge(m.secret,m.publicKey,m.name);
   else if(route==='public-claim')result=store.publicLinks.claim(m.challengeId,m.signature);
   else if(route==='public-recover-challenge')result=store.publicLinks.recoverChallenge(m.secret,m.publicKey);
   else if(route==='public-recover')result=store.publicLinks.recover(m.challengeId,m.signature);
   else if(route==='preview')result=store.preview(m.secret);
   else if(route==='cancel-invite')result=store.cancelInvite(m.secret);
   else if(route==='claim-challenge')result=store.claimChallenge(m.secret,m.publicKey);
   else if(route==='claim')result=store.claim(m.challengeId,m.signature);
   else if(route==='challenge')result=store.grantChallenge(m.grantId,m.op,m.resource??null,m.decision??null);
   else if(route==='execute')result=store.execute(m.challengeId,m.signature);
   else throw Object.assign(Error('Not found'),{status:404});
   send(res,200,JSON.stringify({ok:true,result}),{'Content-Type':'application/json','Referrer-Policy':'no-referrer','Cache-Control':'private, no-store'});return true;
  }catch(e){send(res,e.status||400,JSON.stringify({ok:false,error:e.status?e.message:'Invalid request'}),{'Content-Type':'application/json','Referrer-Policy':'no-referrer','Cache-Control':'private, no-store'});return true}
 };
}
