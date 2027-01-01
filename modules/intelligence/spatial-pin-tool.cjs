// Separate shared KB spatial pin operations; registry must retain existing paired scope.
const {execFile}=require('node:child_process'),{promisify}=require('node:util')
const exec=promisify(execFile)
const name=z=>z.string().trim().min(1).max(120)
const hex=z=>z.string().regex(/^[a-f0-9]{64}$/)
const catalogMethods=Object.freeze(['floor-contact','matched-centers','scan-surface','scan-landmarks','scan-observer'])
function pinDefinition(z){return {name:'pin_spatial_thing',description:'To record an approximate position, add radius and radiusUnit (map, ft or m). A zero radius states a point estimate. Physical radii are converted using the registered map scale, which may be estimated. A retained mask or Box geometryId can replace a native decision ID. For a mask use geometryId with name or entityId and catalog.method. A mask is its own evidence and cannot establish identity by itself. To catalog an object in one step, give a name or existing entityId, decisionEvidenceIds from Box answers and catalog.method. floor-contact assumes the full upright object with visible base standing on the measured floor. scan-landmarks estimates depth from historical 3D landmarks inside one box, which may include background. scan-observer uses map features within the Box or mask recorded by the nearest supporting scan camera, which can see a different surface. scan-surface uses the nearest scan hit, which can be the back of a surface. matched-centers uses two Box IDs of a corresponding stationary center seen by distinct cameras. Keep those assumptions in mind. Attach a versioned spatial placement to an existing named object, activity or concept (entityId from define_entity or get_knowledge kind entities, or a name to resolve an entity or create a physical one), using a historical anchor in the scanned 3D room reconstruction or an evidence-backed approximate candidate region in that same coordinate system. Supply exact existing map entity ID and/or decision receipt IDs from an optically verified world-region observation; or select a candidate from an actual persisted spatial ray/triangulation receipt and matching decision evidence, or use a raycast_scan receipt and its exact matching decision evidence to name an approximate historical scan surface point. The resulting pin is a historical measured candidate or proposed spatial region, not independently verified identity/current visibility. Revise an existing named pin by specifying its prior revision ID. Use native decisionEvidenceIds from ask_decision and the geometryReceiptId from spatial_query. commitCheck confirms storage only. No free-form XYZ or claimed certainty.',schema:{radius:z.number().finite().nonnegative().optional().describe('Estimated position uncertainty around the chosen center, separate from object size or camera search radius.'),radiusUnit:z.enum(['map','m','ft']).optional(),radiusBasis:z.string().trim().min(1).optional(),geometryId:hex(z).optional(),catalog:z.object({method:z.enum(catalogMethods)}).strict().optional(),name:name(z).optional(),entityId:z.string().min(1).max(200).optional(),mapEntity:z.string().min(1).max(200).optional(),decisionEvidenceIds:z.array(hex(z)).min(1).max(16).optional(),geometryReceiptId:hex(z).optional(),candidateId:z.string().min(1).max(200).optional(),revises:hex(z).optional()}}}
function queryDefinition(z){return {name:'query_spatial_pins',description:'Resolve named spatial pins and preserved revisions within the scanned 3D room reconstruction, compare candidate region centers in its shared coordinates, or find candidate named pins near a measured point/radius. Scheduled resolve returns the active position, its meaning and a checkArea when possible. Use fullRead for every revision or detail full on resolve. Use list to see many active placements, their centerXYZ, radius and original observation times together. Use resolve for a specific history. For list and nearby, follow nextPage unchanged. Use operation distance to convert a length, supplying radius and radiusUnit (map, m or ft). Nearby accepts these units too. Distances use the current scale with its basis and status. Current presence is unknown. Use resolved point/region for further spatial query or peer-camera exploration; unresolved or incompatible names return explicit uncertainty.',schema:{detail:z.enum(['brief','full']).optional(),operation:z.enum(['resolve','relation','list','nearby','distance']),name:name(z).optional(),from:name(z).optional(),to:name(z).optional(),point:z.array(z.number().finite()).length(3).optional(),radius:z.number().finite().nonnegative().optional(),radiusUnit:z.enum(['map','ft','m']).optional(),asof:z.string().datetime({offset:true}).optional(),knownAt:z.string().datetime({offset:true}).optional(),limit:z.number().int().min(1).max(50).optional(),offset:z.number().int().min(0).optional()}}}
const pinReasons=new Map([
 ['position radius required','Supply radius with the unit and basis.'],
 ['invalid position radius','Radius must be finite and nonnegative.'],
 ['catalog needs exact Box decisions','Give one native Box ID, or two for matched-centers.'],
 ['no authorized catalog sources','No authorized camera for this observation.'],
 ['two distinct views required for matching','Matched centers require two different camera positions.'],
 ['choose one catalog geometry method','Supply catalog instead of a saved geometry receipt or map anchor.'],
 ['exact decision frame optical witness unavailable','No optical alignment for this exact image. Keep the image observation.'],
 ['exact decision registration no longer available','No retained registration matches the observation.'],
 ['resolve a named entity ID first','Use the entityId of an existing named subject or a name for a new physical entity.'],
 ['name conflicts with entity ID','Use the exact entityId by itself. The supplied name belongs to a different label.'],
 ['ambiguous entity name; use entity ID from get_knowledge entities','The name is ambiguous. Choose the matching entityId from get_knowledge kind entities.'],
 ['unknown decision receipt ID','Use the original native decisionEvidenceIds from ask_decision. The knowledge evidence IDs are separate.'],
 ['not a receipt-backed world region','For a camera image, use spatial_query raycast_scan with the native decisionEvidenceId. Supply its geometryReceiptId and the matching decisionEvidenceIds when the location is useful.'],
 ['scan raycast must link an exact matching decision receipt','Use a scan hit bound to the same native decision receipt as the selected image.'],
 ['actual geometry or measured map candidate required','Supply a measured mapEntity, world-region decision evidence, or a persisted geometry receipt with matching decision evidence.'],
 ['revision must refer to this same named pin','Use query_spatial_pins resolve on this entity, then cite its prior placement revision ID.'],
 ['cyclic spatial revision','That change would create a revision cycle. Inspect the stored revisions.'],
 ['exact source crop decision not matched to ray','Check the selected ray candidate and the source crop of the original decision.'],
 ['model evidence not matched to any actual ray','The selected decisions do not match the source of the rays.'],
 ['identified candidate requires actual model receipt','Include the matching native decisionEvidenceIds with the geometry receipt.'],
 ['scan target does not match the bound image','The selected image and the scan hit have different evidence.'],
 ['geometry map frame mismatch','The geometry receipt is in a different map frame.'],
 ['scan mesh revision changed','The scan mesh has changed since that receipt.'],
 ['no retained stable optical alignment','This view lacks a stable optical registration receipt.'],
 ['scan surface requires recasting with the matching mesh-to-Station transform','The surface point needs a raycast on the current registered mesh.']
])
function diagnostic(text){return Object.assign(Error(text),{code:'HOUSEBOT_PIN_INPUT'})}
async function call(cfg,args,{signal,execute=exec}={}){
 if(typeof cfg?.python!=='string'||typeof cfg.knowledgeDb!=='string'||typeof cfg.state!=='string'||typeof cfg.spatialPinScript!=='string')throw Error('Shared spatial knowledge is not configured.')
 let stdout
 try{
   const reply=await execute(cfg.python,['-B',cfg.spatialPinScript,'--db',cfg.knowledgeDb,'--state',cfg.state,'--args',JSON.stringify(args),...((['pin','list','resolve'].includes(args.operation))?['--authorized-sources',JSON.stringify(cfg.authorizedSources??[])]:[])],
     {windowsHide:true,timeout:10000,maxBuffer:Infinity,signal,env:{...process.env,HOUSEBOT_KNOWLEDGE_ACTOR_CONTEXT:JSON.stringify(cfg.actorContext??null)}})
   stdout=reply.stdout
 }catch(e){
   let error
   try{error=JSON.parse(e.stdout)}catch{}
   if(error?.error==='ValueError'&&pinReasons.has(error.note))throw diagnostic(pinReasons.get(error.note))
   if(error?.error==='FileNotFoundError'&&args.geometryReceiptId)throw diagnostic('A required receipt or map file was unavailable. Check the stored geometryReceiptId.')
   throw e
 }
 const result=JSON.parse(stdout);if(result.status==='error')throw Error('Spatial pin operation unavailable.');return result
}
async function queryPin(z,args,cfg,options){const v=z.object(pinDefinition(z).schema).strict().parse(args);if(v.radius===undefined&&(v.radiusUnit||v.radiusBasis))throw diagnostic('Give radius with its unit or basis.');if(!v.name&&!v.entityId)throw diagnostic('Provide an entity ID or name.');return call(cfg,{operation:'pin',...v},options)}
async function queryPins(z,args,cfg,options){const v=z.object(queryDefinition(z).schema).strict().parse(args);if(['nearby','distance'].includes(v.operation)&&v.radius===undefined)throw diagnostic('Give radius and optional radiusUnit.');if(v.operation==='nearby'&&!v.point)throw diagnostic('Give the center in map coordinates.');return call(cfg,v,options)}
module.exports={catalogMethods,pinDefinition,queryDefinition,queryPin,queryPins}
