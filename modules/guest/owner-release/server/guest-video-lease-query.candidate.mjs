/** Additive owner-authenticated lease query contract for the existing real broker.
 * Caller must resolve the actual authenticated owner; never accept owner ID from
 * Guest request data. `list`/`allows` invoke the existing Guest store. */
export function createGuestVideoLeaseQuery({list,allows,activeGrant,registered,clock=Date.now,ttlMs=5000}){
 if(![list,allows,activeGrant,registered].every(x=>typeof x==='function')||!Number.isSafeInteger(ttlMs)||ttlMs<100||ttlMs>5000)throw Error('Existing owner authorization required');
 return async ({ownerId,op,resource})=>{
  if(typeof ownerId!=='string'||!ownerId||!['camera.live.read','kiosk.live.read'].includes(op)||typeof resource!=='string'||!registered(op,resource,ownerId))throw Error('Exact registered owner video source required');
  const rows=await list(ownerId);const now=clock(),expiresAt=now+ttlMs;
  if(!Array.isArray(rows))throw Error('Owner grant registry unavailable');
  const capabilities=[];for(const g of rows){if(g?.owner!==ownerId||!activeGrant(g)||!allows(g,op,resource)||typeof g.id!=='string')continue;const end=g.accessExpires==null?expiresAt:Math.min(expiresAt,g.accessExpires);if(Number.isFinite(end)&&end>now)capabilities.push({ownerId,op,resource,grantId:g.id,expiresAt:end})}
  return {op,resource,observedAt:now,expiresAt,capabilities};
 };
}
