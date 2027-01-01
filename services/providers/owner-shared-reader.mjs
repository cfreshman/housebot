import {createHash} from 'node:crypto';
// Owner-only adapter for the shared Housebot room/camera component. Source stage.
// Existing paired owner E2E RPC is the trust boundary; browser cannot select a principal.
const cameraOps=new Set(['camera.live.read','kiosk.live.read']);
const cameraActions=new Set(['livekit-support','livekit-open','livekit-close','open','pull','close','snapshot']);
const uuid=x=>typeof x==='string'&&/^[0-9a-f-]{36}$/i.test(x);
const source=x=>typeof x==='string'&&/^[a-z0-9][a-z0-9-]{0,79}$/.test(x);
const publicKey=k=>k&&k.kty==='EC'&&k.crv==='P-256'&&/^[A-Za-z0-9_-]{43}$/.test(k.x||'')&&/^[A-Za-z0-9_-]{43}$/.test(k.y||'')&&!Object.hasOwn(k,'d');
export function createOwnerSharedReadProvider({ownerCode,activeOwner,authority,rawRoom,mapProjection,assets,requestOwnerRead,listCapabilities,requestOwnerRevoke=async()=>{}}){
 if(typeof ownerCode!=='string'||![activeOwner,rawRoom,mapProjection,requestOwnerRead,listCapabilities].every(f=>typeof f==='function')||!authority?.lookup||!assets?.manifest||!assets?.chunk)throw Error('Existing paired owner and canonical sources required');
  const admitted=new Set();
 async function lost(id){if(admitted.has(id)){admitted.delete(id);try{await requestOwnerRevoke({viewerId:id})}catch{}}}
 async function principal(ctx){const id=ctx?.viewerId??null;if(ctx?.active?.()!==true||activeOwner()!==ownerCode){await lost(id);throw Error('Owner unavailable')}if(id!==null){if(!uuid(id))throw Error('Invalid enrolled viewer');const g=await authority.lookup(id);if(!g||g.viewerId!==id||g.owner!==ownerCode||g.scope!=='housebot-app'){await lost(id);throw Error('Owner enrollment unavailable')}}return id}
 async function inventory(viewerId){const r=await listCapabilities({viewerId}),caps=r?.capabilities;if(!Array.isArray(caps)||caps.some(c=>!c||!['map.live.read','camera.live.read','kiosk.live.read'].includes(c.op)||!source(c.resource)||typeof c.label!=='string'||!c.label.trim()))throw Error('Owner registered source inventory unavailable');return {state:'accepted',fixture:false,cacheScope:createHash('sha256').update(JSON.stringify(['housebot-owner-cache-v1',ownerCode,viewerId])).digest('hex'),capabilities:caps.map(({op,resource,label})=>({op,resource,label}))}}
 async function request({op,input={}},ctx){if(!['owner.shared.read','owner.shared.inventory'].includes(op))throw Error('Unknown owner shared read');const viewerId=await principal(ctx);let result;if(op==='owner.shared.inventory'){if(Object.keys(input).length)throw Error('Unexpected inventory input');result=await inventory(viewerId);if(await principal(ctx)!==viewerId)throw Error('Owner enrollment changed');return result}
  if(input.op==='map.live.read'&&input.resource==='home-room'){
   if(input.action==='map'&&Object.keys(input).every(k=>['op','resource','action'].includes(k))){const r=await rawRoom();const {capabilities}=await inventory(viewerId),ids=capabilities.filter(c=>c.op==='camera.live.read').map(c=>c.resource);result=mapProjection(r,ids,true)}
   else if(input.action==='asset-manifest'&&['hybrid','hybrid-preview'].includes(input.variant)&&Object.keys(input).every(k=>['op','resource','action','variant'].includes(k)))result=await assets.manifest({variant:input.variant});
   else if(input.action==='asset-chunk'&&Object.keys(input).every(k=>['op','resource','action','key','offset','version'].includes(k))&&(/^(coarse|medium|full)\.(splat|mesh|orientation)$/.test(input.key)||input.key==='preview.points')&&Number.isSafeInteger(input.offset)&&input.offset>=0&&input.offset%(input.key==='preview.points'?65536:1400000)===0)result=await assets.chunk({key:input.key,offset:input.offset,version:input.version});
   else throw Error('Unknown canonical room read');
  }else if(cameraOps.has(input.op)&&source(input.resource)&&cameraActions.has(input.action)&&publicKey(input.recipientKey)&&Object.keys(input).every(k=>['op','resource','action','layer','streamId','recipientKey'].includes(k))){const {op:opName,resource,action,layer,streamId,recipientKey}=input;if(action==='livekit-open'&&(layer!=='full'&&layer!=='thumbnail')||action==='livekit-close'&&((layer!=='full'&&layer!=='thumbnail')||!uuid(streamId))||['pull','close'].includes(action)&&!uuid(streamId)||action==='snapshot'&&opName!=='camera.live.read')throw Error('Exact camera read required');admitted.add(viewerId);result=await requestOwnerRead({viewerId,op:opName,resource,action,recipientKey,...(layer===undefined?{}:{layer}),...(streamId===undefined?{}:{streamId})});if(!result?.challengeId||!result?.envelope)throw Error('Encrypted camera receipt unavailable');
  }else throw Error('Unknown owner shared read');
  if(await principal(ctx)!==viewerId)throw Error('Owner enrollment changed');return result;
 }
 return {handles:op=>['owner.shared.read','owner.shared.inventory'].includes(op),request,async shutdown(){for(const id of [...admitted])await lost(id)}};
}