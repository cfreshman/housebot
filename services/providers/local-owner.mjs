// Existing owner operation names, payloads and Station read targets.
// Inject installed device owners. No default device names, endpoint, state root or controller.
const statsKinds=new Set(['taxonomy','series','events','durations','coverage','hooks','occupancy','regions'])
export function createLocalHousebotProvider({origin,fetchImpl=fetch,agentCatalog=async()=>[],media=null,assets=null,
  state,readExternalCameras=async()=>[],ownerCameraAvailability=async()=>[],readExternalCameraFeed=async()=>null,
  readKnowledge=async()=>{throw Error('Knowledge provider unavailable')},nativeIds=[]}={}){
 const cameras=new Set(nativeIds)
 const root=new URL(origin);if(root.hostname!=='127.0.0.1'||root.protocol!=='http:')throw Error('Local canonical projection required')
 async function get(path,{binary=false,timeout=12000}={}){
  const r=await fetchImpl(root.origin+path,{cache:'no-store',redirect:'error',signal:AbortSignal.timeout(timeout)})
  if(!r.ok)throw Error('Housebot data unavailable')
  const bytes=Buffer.from(await r.arrayBuffer());if(bytes.length>(binary?2200000:2700000))throw Error('Response too large')
  return binary?{jpeg:bytes.toString('base64'),observedAt:r.headers.get('x-housebot-observed-at'),frameVersion:r.headers.get('x-housebot-frame-version')}:JSON.parse(bytes.toString())
 }
 return async({op,input={}})=>{
  if(op==='room'){const r=await get('/api/housebot'),externalCameras=await readExternalCameras(state,r),liveCameras=await ownerCameraAvailability({state,nativeIds:cameras,room:r,external:externalCameras,mediaEnabled:media?.enabled===true});return {...r,externalCameras,liveCameras,mediaAvailable:media?.enabled===true,roomAssetAvailable:!!assets}}
  if(op==='room.live'){const r=await get('/api/housebot'),externalCameras=await readExternalCameras(state,r),liveCameras=await ownerCameraAvailability({state,nativeIds:cameras,room:r,external:externalCameras,mediaEnabled:media?.enabled===true});return {at:r.at,available:r.available,cameras:r.cameras,externalCameras,liveCameras,room:{floor:r.room?.floor},occupancy:r.occupancy,trackedPositions:r.trackedPositions,calibration:r.calibration}}
  if(op==='room.asset.manifest'&&assets)return assets.manifest(input)
  if(op==='room.asset.chunk'&&assets)return assets.chunk(input)
  if(op==='camera.stream.open'&&media)return media.open(input.camera)
  if(op==='camera.stream.pull'&&media)return media.pull(input.id)
  if(op==='camera.stream.close'&&media)return media.close(input.id)
  if(op==='camera.snapshot'&&cameras.has(input.camera))return get('/api/housebot/feed/'+input.camera,{binary:true})
  if(op==='camera.snapshot'){const f=await readExternalCameraFeed(input.camera);if(!f)throw Error('Current registered sensor frame unavailable');return {jpeg:f.buffer.toString('base64'),observedAt:f.meta.observedAt,frameVersion:f.meta.version,sha256:f.meta.sha256,width:f.meta.width,height:f.meta.height}}
  if(op==='stats'&&statsKinds.has(input.kind)){
   const p=new URLSearchParams();for(const k of ['kind','start','end','timezone','event','bucket','limit'])if(input[k]!=null)p.set(k,String(input[k]))
   if(Object.keys(input).some(k=>!p.has(k)))throw Error('Unknown stats parameter')
   return get('/api/living-stats?'+p)
  }
  if(op==='knowledge.explore')return readKnowledge(input)
  if(op==='agent.catalog')return {tools:await agentCatalog()}
  throw Error('Unknown Housebot operation')
 }
}

