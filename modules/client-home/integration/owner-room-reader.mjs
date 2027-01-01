import {createOwnerSharedReadClient} from './owner-shared-read-client.mjs';
import {createRoomAssetClient,createCameraStreamClient,clearRoomCache} from './shared-room-reader.mjs';
// Each existing paired RPC connection permits one outstanding request. A small lazy pool
// permits the common renderer's chunk/camera overlap without changing its transport contract.
export function createOwnerReadPool(newClient,{limit=3}={}){
 const lanes=[],pending=[];let closed=false;
 function drain(){if(closed)return;while(pending.length){let lane=lanes.find(v=>!v.busy);if(!lane){if(lanes.length>=limit)return;try{lane={client:newClient(),busy:false};lanes.push(lane)}catch(e){pending.shift().reject(e);continue}}const job=pending.shift();lane.busy=true;Promise.resolve().then(()=>lane.client.request(job.op,job.input)).then(v=>closed?job.reject(Error('Closed')):job.resolve(v),job.reject).finally(()=>{lane.busy=false;drain()})}}
 return {request(op,input={}){if(closed)return Promise.reject(Error('Closed'));return new Promise((resolve,reject)=>{pending.push({op,input,resolve,reject});drain()})},close(){if(closed)return;closed=true;while(pending.length)pending.shift().reject(Error('Closed'));for(const lane of lanes)try{lane.client.close()}catch{}}};
}
export async function createOwnerRoomReader({newClient}){
 const authority=createOwnerReadPool(newClient),binding={owner:true};let closed=false;
 const request=(op,input={})=>{if(closed)throw Error('Closed');return authority.request(op,input)};
 let receipt;try{receipt=await request('owner.shared.inventory',{})}catch(e){authority.close();throw e}
 if(receipt?.state!=='accepted'||!Array.isArray(receipt?.capabilities)){authority.close();throw Error('Owner room authority unavailable')}
 const capabilities=receipt.capabilities.filter(c=>c&&['map.live.read','camera.live.read','kiosk.live.read'].includes(c.op)&&typeof c.resource==='string');
 const cacheScope=typeof receipt.cacheScope==='string'&&/^[a-f0-9]{64}$/i.test(receipt.cacheScope)?'owner:'+receipt.cacheScope:null,grant={state:'accepted',fixture:false,capabilities};
 const active=()=>!closed,read=createOwnerSharedReadClient({request,active});
 function requireCap(cap){if(!capabilities.some(c=>c.op===cap.op&&c.resource===cap.resource))throw Error('Capability not granted')}
 const realRead=async(cap,action,streamId=null,bound=binding,extra={})=>{if(bound!==binding)throw Error('Owner scope ended');requireCap(cap);return read(cap,action,streamId,extra)};
 const roomClient=cap=>{requireCap(cap);return createRoomAssetClient({cap,read,cacheScope,scopeActive:active})};
 const cameraClient=cap=>{requireCap(cap);return createCameraStreamClient({cap,read,scopeActive:active})};
 async function inventoryChanged(){const next=await request('owner.shared.inventory',{});if(next?.state!=='accepted'||!Array.isArray(next.capabilities))throw Error('Owner scope ended');return JSON.stringify(next.capabilities.filter(c=>c&&['map.live.read','camera.live.read','kiosk.live.read'].includes(c.op)&&typeof c.resource==='string'))!==JSON.stringify(capabilities)||((typeof next.cacheScope==='string'?'owner:'+next.cacheScope:null)!==cacheScope)}
 return {grant,device:binding,inventoryChanged,realRead,roomClient,cameraClient,denied:e=>/grant unavailable|proof rejected|capability not granted|revoked|owner scope ended/i.test(String(e?.message)),readDenied:()=>{if(cacheScope)void clearRoomCache(cacheScope)},close(){closed=true;authority.close()}};
}
