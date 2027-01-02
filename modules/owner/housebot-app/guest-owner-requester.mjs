// Owner-only PC-side forwarding through the existing E2E Housebot RPC.
// Do not place this module or desktop proof in browser assets.
import {readFile,writeFile,rename,unlink} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
const routes=new Map([['guest.owner.presets','owner-preset-list'],['guest.owner.invite','owner-invite-preset'],['guest.owner.invitations','owner-invitations'],['guest.owner.revoke','owner-revoke'],['guest.owner.cancel','owner-invite-cancel'],['guest.owner.rename','owner-invite-rename'],['guest.owner.invite-permissions','owner-invite-permissions'],['guest.owner.public-link-permissions','owner-public-link-permissions'],['guest.owner.copy','owner-invite-copy'],['guest.owner.replace','owner-invite-replace'],['guest.owner.recordingPreference','owner-recording-preference'],['guest.owner.public-links','owner-public-links'],['guest.owner.public-link-create','owner-public-link-create'],['guest.owner.public-link-copy','owner-public-link-copy'],['guest.owner.public-link-revoke','owner-public-link-revoke'],['guest.owner.public-link-recording-preference','owner-public-link-recording-preference']]);
const ID=/^[a-f0-9-]{36}$/i;
const deny=m=>{throw Error(m)};

// Existing signed local owner feed read and ordinary TALK controller, independent of the Station browser.
const feedId=x=>typeof x==='string'&&ID.test(x);
function feedSnapshot(v){if(!v||!Number.isSafeInteger(v.asOf)||!/^[a-f0-9]{64}$/.test(v.scope||'')||!(v.cursor===null||feedId(v.cursor))||!Array.isArray(v.events))deny('Feed cursor unavailable');return v}
async function feedState(file){try{const v=JSON.parse(await readFile(file,'utf8'));if(v.schema!==1||!/^[a-f0-9]{64}$/.test(v.scope||'')||!(v.cursor===null||feedId(v.cursor)))deny('Invalid announcement cursor');return v}catch(e){if(e.code==='ENOENT')return null;throw e}}
async function saveFeedState(file,state){const tmp=file+'.'+randomUUID()+'.tmp';try{await writeFile(tmp,JSON.stringify(state)+'\n',{flag:'wx',mode:0o600});await rename(tmp,file)}catch(e){await unlink(tmp).catch(()=>{});throw e}}
export async function seedGuestFeedAnnouncements({file,read}){const existing=await feedState(file);if(existing)return existing;const v=feedSnapshot(await read()),state={schema:1,scope:v.scope,cursor:v.cursor};await saveFeedState(file,state);return state}
export function createGuestFeedAnnouncements({file,read,talk,active,intervalMs=10000,onUnavailable=()=>{}}){
 let closed=false,timer=null,running=null,initialized=false;
 async function cycle(){if(closed||!active())return;let state=await feedState(file);if(!initialized||!state){const snapshot=feedSnapshot(await read());if(closed||!active())return;if(!state||state.scope!==snapshot.scope){state={schema:1,scope:snapshot.scope,cursor:snapshot.cursor};await saveFeedState(file,state)}initialized=true}
  const packet=feedSnapshot(await read({after:state.cursor}));if(packet.scope!==state.scope)deny('Feed household changed');
  const seen=new Set();for(const event of packet.events){if(closed||!active())return;if(!feedId(event?.id)||event.id===state.cursor||seen.has(event.id)||typeof event.label!=='string'||!event.label.trim()||event.label.length>96||/[\u0000-\u001f\u007f]/.test(event.label)||!Number.isSafeInteger(event.at))deny('Invalid accepted feed event');seen.add(event.id);const text=event.label+' just fed you';
   const result=await talk({id:event.id,text});if(result?.timer?.id!==event.id||result.timer.kind!=='speak')deny('Unconfirmed TALK receipt');
   // Once the incumbent durable TALK request has accepted the exact feed UUID,
   // persist even if this loop is closing. A lost ACK retries that same id.
   state={schema:1,scope:state.scope,cursor:event.id};await saveFeedState(file,state)
  }
 }
 const runOnce=()=>{if(!running)running=cycle().finally(()=>{running=null});return running};
 const loop=async()=>{try{await runOnce()}catch{onUnavailable()}finally{if(!closed)timer=setTimeout(loop,intervalMs)}};
 return {runOnce,start(){if(!closed&&!timer){timer=setTimeout(loop,0)}},async close(){closed=true;clearTimeout(timer);await running?.catch(()=>{})}};
}

export function createGuestOwnerRequester({origin,ownerCode,desktopToken,authority,activeOwner=()=>ownerCode,fetchImpl=fetch}){
 const url=new URL(origin);if(url.protocol!=='https:'||url.origin!==origin)deny('Verified owner relay origin required');
 if(!authority?.lookup||typeof ownerCode!=='string'||typeof desktopToken!=='string')deny('Owner relay unavailable');
 async function authorize(ctx){if(ctx?.active?.()!==true||activeOwner()!==ownerCode)deny('Owner required');if(ctx.viewerId!==undefined&&ctx.viewerId!==null){const grant=await authority.lookup(ctx.viewerId);if(!grant||grant.owner!==ownerCode||grant.scope!=='housebot-app')deny('Owner app enrollment required')}}
 return {handles:op=>routes.has(op),async stationFeeds(ctx,{after}={}){if(after!==undefined&&after!==null&&!feedId(after))deny('Invalid feed cursor');await authorize(ctx);if(ctx?.viewerId!==undefined&&ctx.viewerId!==null)deny('Local Station required');const r=await fetchImpl(url.origin+'/v1/housebot-guest/owner-feeds',{method:'POST',headers:{'content-type':'application/json',origin:url.origin,'x-th-key':desktopToken},body:JSON.stringify({device:ownerCode,...(after===undefined?{}:{after})}),cache:'no-store',redirect:'error',credentials:'omit',signal:AbortSignal.timeout(8000)});const packet=await r.json().catch(()=>null);if(!r.ok||packet?.ok!==true)deny('Guest feed unavailable');await authorize(ctx);return packet.result},async request({op,input={}},ctx){const route=routes.get(op);if(!route)deny('Unsupported owner guest operation');await authorize(ctx);
  let data={device:ownerCode};
  if(op==='guest.owner.invite'){const permanent=input.permanent===true,redeemWindowMs=input.redeemWindowMs===undefined?900000:input.redeemWindowMs,accessDurationMs=input.accessDurationMs===undefined?86400000:input.accessDurationMs;if(typeof input.name!=='string'||typeof input.preset!=='string'||(input.permanent!==undefined&&typeof input.permanent!=='boolean')||!Number.isSafeInteger(redeemWindowMs)||permanent&&Object.hasOwn(input,'accessDurationMs')||!permanent&&!Number.isSafeInteger(accessDurationMs))deny('Invalid invitation details');data={...data,name:input.name,preset:input.preset,redeemWindowMs,permanent,...(permanent?{}:{accessDurationMs})}}
  if(op==='guest.owner.public-links'){if(Object.keys(input).length)deny('Unexpected public link list parameters')}
  if(op==='guest.owner.public-link-create'){if(Object.keys(input).some(k=>!['preset','ttlMs','maxUses','label','recordingEnabled'].includes(k))||!['full-caller','audio-caller','video-caller'].includes(input.preset)||input.ttlMs!==null&&(!Number.isSafeInteger(input.ttlMs)||input.ttlMs<=0)||input.maxUses!==null&&(!Number.isSafeInteger(input.maxUses)||input.maxUses<=0)||input.label!==undefined&&typeof input.label!=='string'||input.recordingEnabled!==undefined&&typeof input.recordingEnabled!=='boolean')deny('Invalid public link details');data={...data,preset:input.preset,ttlMs:input.ttlMs,maxUses:input.maxUses,...(input.label===undefined?{}:{label:input.label}),...(input.recordingEnabled===undefined?{}:{recordingEnabled:input.recordingEnabled})}}
  if(['guest.owner.invite-permissions','guest.owner.public-link-permissions'].includes(op)){const pub=op==='guest.owner.public-link-permissions',key=pub?'linkId':'inviteId',names=pub?['full-caller','audio-caller','video-caller']:['full-trust','full-caller','audio-caller','video-caller'];if(Object.keys(input).some(k=>![key,'preset','expectedPreset'].includes(k))||!ID.test(input[key]||'')||!names.includes(input.preset)||!names.includes(input.expectedPreset))deny('Invalid invitation permissions');data[key]=input[key];data.preset=input.preset;data.expectedPreset=input.expectedPreset}
  if(op==='guest.owner.public-link-recording-preference'){if(Object.keys(input).some(k=>!['linkId','recordingEnabled'].includes(k))||!ID.test(input.linkId||'')||typeof input.recordingEnabled!=='boolean')deny('Invalid link recording preference');data.linkId=input.linkId;data.recordingEnabled=input.recordingEnabled} if(['guest.owner.public-link-copy','guest.owner.public-link-revoke'].includes(op)){if(Object.keys(input).some(k=>k!=='linkId')||!ID.test(input.linkId||''))deny('Invalid public link');data.linkId=input.linkId}
  if(op==='guest.owner.recordingPreference'){if(!ID.test(input.grantId||'')||typeof input.recordingEnabled!=='boolean')deny('Invalid recording preference');data.grantId=input.grantId;data.recordingEnabled=input.recordingEnabled}
  if(op==='guest.owner.revoke'){if(!ID.test(input.grantId||''))deny('Invalid grant');data.grantId=input.grantId}
  if(['guest.owner.cancel','guest.owner.copy','guest.owner.replace'].includes(op)){if(!ID.test(input.inviteId||''))deny('Invalid invitation');data.inviteId=input.inviteId}
  if(op==='guest.owner.rename'){if(!ID.test(input.inviteId||'')||typeof input.name!=='string'||!input.name.trim()||input.name.trim().length>96||/[\u0000-\u001f\u007f]/.test(input.name))deny('Invalid guest name');data.inviteId=input.inviteId;data.name=input.name.trim()}
  await authorize(ctx);
  const r=await fetchImpl(url.origin+'/v1/housebot-guest/'+route,{method:'POST',headers:{'content-type':'application/json',origin:url.origin,'x-th-key':desktopToken},body:JSON.stringify(data),cache:'no-store',redirect:'error',credentials:'omit',signal:AbortSignal.timeout(8000)});
  const packet=await r.json().catch(()=>null);if(!r.ok||packet?.ok!==true)deny('Guest owner request unavailable');await authorize(ctx);return packet.result;
 }};
}

