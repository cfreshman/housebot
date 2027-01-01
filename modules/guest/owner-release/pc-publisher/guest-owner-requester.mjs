// Owner-only PC-side forwarding through the existing E2E Housebot RPC.
// Do not place this module or desktop proof in browser assets.
const routes=new Map([['guest.owner.presets','owner-preset-list'],['guest.owner.invite','owner-invite-preset'],['guest.owner.invitations','owner-invitations'],['guest.owner.revoke','owner-revoke'],['guest.owner.cancel','owner-invite-cancel']]);
const ID=/^[a-f0-9-]{36}$/i;
const deny=m=>{throw Error(m)};
export function createGuestOwnerRequester({origin,ownerCode,desktopToken,authority,activeOwner=()=>ownerCode,fetchImpl=fetch}){
 const url=new URL(origin);if(url.protocol!=='https:'||url.origin!==origin)deny('Verified owner relay origin required');
 if(!authority?.lookup||typeof ownerCode!=='string'||typeof desktopToken!=='string')deny('Owner relay unavailable');
 async function authorize(ctx){if(ctx?.active?.()!==true||activeOwner()!==ownerCode)deny('Owner required');if(ctx.viewerId!==undefined&&ctx.viewerId!==null){const grant=await authority.lookup(ctx.viewerId);if(!grant||grant.owner!==ownerCode||grant.scope!=='housebot-app')deny('Owner app enrollment required')}}
 return {handles:op=>routes.has(op),async request({op,input={}},ctx){const route=routes.get(op);if(!route)deny('Unsupported owner guest operation');await authorize(ctx);
  let data={device:ownerCode};
  if(op==='guest.owner.invite'){if(typeof input.name!=='string'||typeof input.preset!=='string'||!Number.isSafeInteger(input.redeemWindowMs)||!Number.isSafeInteger(input.accessDurationMs))deny('Invalid invitation details');data={...data,name:input.name,preset:input.preset,redeemWindowMs:input.redeemWindowMs,accessDurationMs:input.accessDurationMs}}
  if(op==='guest.owner.revoke'){if(!ID.test(input.grantId||''))deny('Invalid grant');data.grantId=input.grantId}
  if(op==='guest.owner.cancel'){if(!ID.test(input.inviteId||''))deny('Invalid invitation');data.inviteId=input.inviteId}
  await authorize(ctx);
  const r=await fetchImpl(url.origin+'/v1/housebot-guest/'+route,{method:'POST',headers:{'content-type':'application/json',origin:url.origin,'x-th-key':desktopToken},body:JSON.stringify(data),cache:'no-store',redirect:'error',credentials:'omit',signal:AbortSignal.timeout(8000)});
  const packet=await r.json().catch(()=>null);if(!r.ok||packet?.ok!==true)deny('Guest owner request unavailable');await authorize(ctx);return packet.result;
 }};
}
