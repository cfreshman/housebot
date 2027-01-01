const routes={list:'owner-real-intercom-list',capabilities:'owner-real-intercom-capabilities',remove:'owner-real-intercom-kick',end:'owner-real-intercom-end'};
export function createOwnerGroupIntercomRpc({origin,getAuth,fetchImpl=fetch}){
 const u=new URL(origin);if(u.protocol!=='https:'||u.origin!==origin||typeof getAuth!=='function')throw Error('Existing paired owner relay required');
 async function request(action,data){
  const route=routes[action],auth=getAuth();if(!route||!auth?.device||!auth?.token)throw Error('Owner unavailable');
  const r=await fetchImpl(origin+'/v1/housebot-guest/'+route,{method:'POST',headers:{'Content-Type':'application/json',Origin:origin,'x-th-key':auth.token},body:JSON.stringify({...data,device:auth.device}),cache:'no-store',redirect:'error',credentials:'omit',signal:AbortSignal.timeout(action==='list'?1800:7000)});
  const latest=getAuth();if(latest?.device!==auth.device||latest?.token!==auth.token||!r.ok)throw Error('Owner request unavailable');
  const x=await r.json();if(x?.ok!==true||getAuth()?.device!==auth.device)throw Error('Owner request unconfirmed');return x.result;
 }
 return {list:async()=>{const [rows,controls]=await Promise.all([request('list',{}),request('capabilities',{})]);if(!Array.isArray(rows)||controls?.group!==true)throw Error('Group intercom unavailable');return {rows,controls}},act:async(action,data)=>{if(!['remove','end'].includes(action)||typeof data?.callId!=='string'||typeof data.sessionId!=='string'||!Number.isSafeInteger(data.rosterRevision)||action!=='end'&&typeof data.participantId!=='string')throw Error('Exact roster action required');return request(action,{callId:data.callId,...(action==='remove'?{participantId:data.participantId}:{})})}};
}
