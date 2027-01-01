// Mount only behind existing same-origin paired owner gate. No real media/actions in fixture.
export function guestHandler({store,origin,resolveOwner,collect,send,resolveOwnerCapabilities,ownerPolicy=null}){
 return async(req,res,path)=>{
  if(!path.startsWith('/v1/housebot-guest/'))return false;
  const route=path.slice('/v1/housebot-guest/'.length);
  try {
   if(req.method!=='POST'||req.headers.origin!==origin)throw Object.assign(Error('Origin or method refused'),{status:403});
   const m=JSON.parse((await collect(req,16384)).toString());let result;
   if(route.startsWith('owner-')){
    const owner=await resolveOwner(req,m);if(!owner)throw Object.assign(Error('Owner required'),{status:403});
    if(route==='owner-preset-list'){if(!ownerPolicy)throw Object.assign(Error('Owner Guest unavailable'),{status:503});result=await ownerPolicy.list()}
    else if(route==='owner-invite-preset'){if(!ownerPolicy)throw Object.assign(Error('Owner Guest unavailable'),{status:503});if(Object.keys(m).some(k=>!['device','name','preset','redeemWindowMs','accessDurationMs'].includes(k))||typeof m.name!=='string'||!Number.isSafeInteger(m.redeemWindowMs)||m.redeemWindowMs<60000||!Number.isSafeInteger(m.accessDurationMs))throw Object.assign(Error('Invalid invitation details'),{status:400});const selected=await ownerPolicy.select(m.preset);result=store.issue(owner,selected.homeId,selected.capabilities,{ttlMs:m.redeemWindowMs,name:m.name,accessDurationMs:m.accessDurationMs,preset:selected.id})}
    else if(route==='owner-invitations')result=store.listInvitations(owner);
    else if(route==='owner-invite-cancel')result=store.cancelOwnedInvite(owner,m.inviteId);
    else if(route==='owner-invite'){const selected=await resolveOwnerCapabilities(owner,m.homeId,m.capabilities);result=store.issue(owner,m.homeId,selected)}
    else if(route==='owner-revoke')result=store.revoke(owner,m.grantId);
    else if(route==='owner-list')result=store.list(owner);else if(route==='owner-intercom-list')result=store.intercomList(owner);else if(route==='owner-intercom-decision')result=store.intercomDecision(owner,m.callId,m.decision,m.cameraResource??null);else throw Object.assign(Error('Not found'),{status:404})
   }else if(route==='preview')result=store.preview(m.secret);
   else if(route==='cancel-invite')result=store.cancelInvite(m.secret);
   else if(route==='claim-challenge')result=store.claimChallenge(m.secret,m.publicKey);
   else if(route==='claim')result=store.claim(m.challengeId,m.signature);
   else if(route==='challenge')result=store.grantChallenge(m.grantId,m.op,m.resource??null,m.decision??null);
   else if(route==='execute')result=store.execute(m.challengeId,m.signature);
   else throw Object.assign(Error('Not found'),{status:404});
   send(res,200,JSON.stringify({ok:true,result}),{'Content-Type':'application/json','Referrer-Policy':'no-referrer'});return true;
  }catch(e){send(res,e.status||400,JSON.stringify({ok:false,error:e.status?e.message:'Invalid request'}),{'Content-Type':'application/json','Referrer-Policy':'no-referrer'});return true}
 };
}
