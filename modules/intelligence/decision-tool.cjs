/* Staged Turtle Hares sense-tool adapter; import explicitly during integration, not registered now.
 * Use same pairing/authority checks as querySense in bridge.mjs.
 * Model/provider/port/python/script/state come from verified owner configuration, never tool arguments.
 */
const {execFile}=require('node:child_process')
const {promisify}=require('node:util')
const exec=promisify(execFile)
const occupancyView=require('./occupancy-agent-view.cjs')
// Model-facing clarity only: raw immutable receipts and numeric geometry guards are unchanged.
function agentFrameGeometry(frame){
 if(!frame||typeof frame!=='object') return frame;
 const out={...frame};
 if(Object.hasOwn(out,'worldGeometryEligible')){out.posePipelineGeometryEligible=out.worldGeometryEligible;delete out.worldGeometryEligible}
 if(out.region&&Object.hasOwn(out.region,'worldProjectionVerified')){
   out.region={...out.region,alreadyProjected3DRegion:out.region.worldProjectionVerified};delete out.region.worldProjectionVerified;
 }
 if(Array.isArray(out.views))out.views=out.views.map(agentFrameGeometry);
 const witness=frame.decisionRayWitness||frame.staticWorldProjection;
 const verified=witness?.alignment?.verifiedSameView===true&&witness.alignment.sameViewEvidence?.status==='stable';
 if(witness||frame.region||Array.isArray(frame.views))out.spatialGrounding={cameraRayEvidence:verified?'exact-image-optically-aligned':Array.isArray(out.views)&&out.views.some(v=>v.spatialGrounding?.cameraRayEvidence==='exact-image-optically-aligned')?'aligned-camera-views':'no-exact-image-ray-witness',objectDepthEstablished:false,note:'Pose pipeline eligibility is unrelated to independent camera alignment. An aligned image crop has usable ray evidence, not a known object depth. For a recognized object with a fitting catalog option, use pin_spatial_thing directly. For a separate depth investigation, ray_search rechecks registration and map revision.'};
 return out;
}
function boxHasArea({box:b}){
 return b?.left<b?.right&&b?.top<b?.bottom;
}
function boxView(result,q){
 const views=result.frame.views||[result.frame], a=result.answers[q];
 if(views.length===1)return views[0];
 const selected=result.targetObservations?.[q], i=selected?.imageIndex;
 if(!['indexed-one-still-v1','mixed-native-stills-v1'].includes(result.frame.presentationMode)||!Number.isInteger(i)||
    a?.providerImageIndex!==0||a.imageIndex!==i||!views[i]||
    selected.source!==views[i].source||selected.observedAt!==views[i].observedAt)return null;
 return views[i];
}
function decisionRayOptions(result){
 if(!result.persisted||!result.evidenceIds)return [];
 const frame=result.frame;const views=frame?.views||[frame];const entries=Object.entries(result.evidenceIds).filter(([,v])=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v));
 const aligned=views.filter(v=>(v?.decisionRayWitness||v?.staticWorldProjection)?.alignment?.verifiedSameView===true&&(v.decisionRayWitness||v.staticWorldProjection)?.alignment?.sameViewEvidence?.status==='stable');
 return entries.flatMap(([q,decisionEvidenceId])=>{
   const target=result.targetObservations?.[q]?.imageIndex;
   return aligned.filter(v=>target===undefined ? views.filter(x=>x.source===v.source).length===1 : views[target]===v)
     .filter(v=>result.answers?.[q]?.type==='box'?boxView(result,q)===v&&boxHasArea(result.answers[q]):v.region?.normalized?.length===4)
     .map(v=>({operation:'ray_search',decisionEvidenceId,source:v.source}));
 });
}
// Explain exact box handoff using only the returned evidence and existing scan options.
function describeBoxRaycasts(result,scanMesh){
 const boxes=Object.entries(result.answers).filter(([,a])=>a?.type==='box');
 if(!boxes.length)return;
 const items=boxes.map(([questionId,answer])=>{
   const view=boxView(result,questionId);
   const witness=view?.decisionRayWitness||view?.staticWorldProjection;
   const id=result.evidenceIds?.[questionId];
   const unavailable=reason=>({questionId,status:'unavailable',reason});
   if(!result.persisted||typeof id!=='string'||!/^[a-f0-9]{64}$/.test(id))return unavailable('No persisted decision ID is available for this box.');
   if(!view?.source)return unavailable('An exact box ray needs one identified camera image.');
   if(!boxHasArea(answer))return unavailable('The returned box has no positive area.');
   if(!witness){
     const reason=view.rayAlignment?.status==='unavailable'&&typeof view.rayAlignment.reason==='string'?view.rayAlignment.reason.trim().slice(0,200):'';
     return unavailable((reason||'No retained exact optical alignment for this frame.')+' The 2D observation remains usable.');
   }
   if(witness.alignment?.verifiedSameView!==true||witness.alignment.sameViewEvidence?.status!=='stable')return unavailable('This frame lacks verified stable alignment to its registered camera view.');
   if(!scanMesh)return unavailable('No scanned mesh is configured for this decision tool.');
   const args=result.scanRaycastAffordance?.options.find(o=>o.decisionEvidenceId===id&&o.source===view.source);
   return args?{questionId,status:'ready-to-request',arguments:args}:unavailable('No matching scan request was returned for this box.');
 });
 result.boxRaycasts={tool:'spatial_query',items,note:'For a separate scan check, use the ready arguments unchanged. Registration and map revision are rechecked and the ray may miss. A hit is a provisional scan intersection along the box center ray. Map alignment, depth, visibility and identity may be uncertain. Unavailable applies only to this exact box raycast.'};
}
function definition(z){
  const fields={id:z.string().min(1).max(80),
    imageIndex:z.number().int().min(0).optional().describe('Zero-based position among the ordered still images. A single senseRequestId may supply several images. Omit for a joint judgment.'),
    subject:z.string().min(1).max(400),
    attribute:z.string().min(1).max(400),instructions:z.string().min(1).max(400)}
  const option=z.string().min(1).max(200)
  const choiceCriteria=z.record(z.string(),option).refine(x=>Object.keys(x).length>=2&&Object.keys(x).length<=255,'Choice criteria must have 2-255 named options.').describe('Named criteria descriptions; include an unknown option when evidence may be insufficient.')
  const question=z.discriminatedUnion('type',[
    z.object({...fields,type:z.literal('noul'),criteria:z.object({true:option.optional(),false:option.optional()}).strict().optional()}).strict(),
    z.object({...fields,type:z.literal('choice'),criteria:choiceCriteria}).strict(),
    z.object({...fields,type:z.literal('score'),criteria:z.array(z.union([option,z.record(z.string(),z.unknown()),z.array(z.unknown())])).min(2).max(10)}).strict(),
    z.object({...fields,type:z.literal('box')}).strict(),
    z.object({...fields,type:z.literal('temporal_grounding')}).strict()
  ])
  const selection=z.object({source:z.string().min(1).max(120),region:z.array(z.number().min(0).max(1)).length(4).optional()}).strict();
  const schema={images:z.array(selection).min(1).max(8).optional().describe('Ordered explicit current camera images or crops, independent exposures; no montage.'),video:selection.extend({timeRange:z.object({durationSeconds:z.number().min(1).max(10).optional(),startAt:z.string().datetime({offset:true}).optional(),endAt:z.string().datetime({offset:true}).optional()}).strict()}).optional().describe('One selected camera video, trailing seconds or explicit start/end within available volatile history; no audio.'),state:z.union([z.string().min(1),z.record(z.string(),z.unknown()),z.array(z.unknown())]).optional().describe('Explicit relevant text and facts to send to the decision model. It cannot see your conversations, tools, memory or map; provide the needed evidence here. May be used alone with no camera, or alongside selected camera crops.'),source:z.string().min(1).max(120).optional().describe('Exact camera source from sense_capabilities, with image region. Omit source and region when using worldRegion.'),region:z.array(z.number().min(0).max(1)).length(4).optional().describe('Normalized image bounds [left,top,right,bottom] from top-left origin. A camera image crop needs no pose or world registration. Cloud current asks require an explicit meaningful crop.'),evidenceMode:z.enum(['current','reviewed-replay']).optional().describe('Omit for ordinary local use, including stored references. Current selects a current camera request. Reviewed-replay is only for explicitly approved legacy cloud replay.'),worldRegion:z.object({point:z.array(z.number().finite()).length(3),radius:z.number().finite().positive()}).strict().optional().describe('A target point plus surrounding radius in the scanned 3D reconstruction of the physical room (Station display XYZ from get_scene, positive radius in unscaled scan units). Mutually exclusive with source/region. Configured local or cloud backend queries authorized optically reverified crops only from cameras where the center point projects inside the calibrated frame; surrounding radius is context; obstruction unknown.'),
    questions:z.array(question).min(1).max(16)}
  return {name:'ask_decision',description:'Ask up to 16 independent questions of supplied evidence. For one stored video use references with its artifactId and format original. The recorded frames and timing stay together. Use individual stills for boxes or imageIndex. Provide any needed context explicitly. Supply enough evidence for a human shown only the state and images to answer each question. Use ordinary text in state to describe relevant known facts, reference objects or historical evidence; do not expect an ID to carry its meaning. Subject and attribute travel with each instruction. Give one concrete judgment per question. Use imageIndex to target one of the ordered images. Batch independent questions over the same evidence; dependent follow-ups need a new request. If a crop omits the object or needed surroundings, widen it. The local or cloud backend receives the supplied state and selected authorized images. Omit all media selection for text/structured-data-only questions. Alternatively images selects ordered distinct current crops or full frames; video selects one camera and a 1-10 second trailing or explicit time range, sampled actual frames only. No audio. Media modes are mutually exclusive. Use source and normalized image region [left,top,right,bottom] from top-left origin (camera selection via sense_capabilities, no pose required), OR worldRegion point/radius from measured get_scene coordinates. For worldRegion, only authorized statically reverified camera views containing the projected center point are sent together; the radius supplies surrounding context. A target can be obstructed; excluded cameras are not evidence of absence; exposures are not synchronized. Noul returns a probability and optional true/false criteria; Choice returns named option probabilities (2-255 local options); Score returns a zero-based ordinal expectation and distribution over 2-10 ordered criteria; Box returns normalized XYXY coordinates and predicted IoU for one target in one still. With multiple selected stills, give every Box an explicit zero-based imageIndex. Each Box sees only its targeted image. Choice, Noul and Score questions can accompany boxes and see the whole ordered selection, even with a target index. If all questions are boxes, target every supplied image. The returned coordinates are normalized within that image or crop; Temporal Grounding returns relative start/end seconds, normalized segment and predicted temporal IoU for one video. Local SenseNova supports these five types; legacy cloud supports only Noul and Choice on image/state. Box and Temporal Grounding always return locations on success. Neither tests presence. For event occurrence and timing, include a separate Noul or Choice question in the same video request. The timing score estimates interval overlap. Returns distributions, exact frame time and uncertainty, not facts or raw media. Source from sense_capabilities. To place a recognizable subject directly, use pin_spatial_thing with a matching catalog option and a stable name or entityId. Optical alignment can support a ray even with the pose pipeline disabled. For a separate geometric check, spatial_query raycast_scan finds the first scanned surface, and ray_search looks for peer-camera depth along the exact image ray. Persisted optically verified world-region results also include candidate pin_spatial_thing arguments with exact evidence IDs; resolve the existing name first and create/revise only if useful.',schema}
}
async function queryDecision(z,args,cfg,{signal,execute=exec}={}){
 const refs=require('./sensory-tools.cjs')
 const def=definition(z),valid=z.object({...def.schema,references:refs.references(z,{allowRegion:true})}).strict().parse(args)
 refs.validate(valid)
 if(valid.references&&cfg?.provider!=='systemone-native'&&!cfg?.cloudContract)throw refs.invalid('This provider has no resolver for the local workspace.')
 const modes=[valid.source,valid.worldRegion,valid.images,valid.video,valid.references].filter(Boolean).length;
 // One reference can yield several ordered stills, or no image at all.
 // The authorized resolver validates those indexes against the actual views
 // before calling the model. Only an explicit image list has a known length here.
 if(!valid.references&&valid.questions.some(q=>q.imageIndex!==undefined&&(!valid.images||q.imageIndex>=valid.images.length)))
    throw Object.assign(Error('Decision tool error: validate-plan / imageIndex requires a selected image starting at zero. This is not a negative observation.'),{reason:'outside-image-selection'});
 if(modes>1||valid.region&&!valid.source||!modes&&valid.state===undefined)throw Error('Decision tool error: provide state, source/region, or worldRegion. This is not a negative observation.')
 if(!cfg||typeof cfg.python!=='string'||typeof cfg.script!=='string'||typeof cfg.provider!=='string'||typeof cfg.model!=='string')throw Error('Decision provider is not configured.')
 if(cfg.cloudContract&&valid.questions.some(q=>q.type==='temporal_grounding'))throw Error('Decision unavailable: Jev does not support native temporal grounding. This is not a negative observation.')
 if(cfg.cloudContract&&valid.video)throw Error('Decision unavailable: Jev does not accept native video; select necessary still images explicitly. No image was sent.')
 let command
 if(cfg.provider==='typesafe-cloud'&&!cfg.cloudContract){
   if(valid.images||valid.video||valid.state!==undefined&&typeof valid.state!=='string'||valid.questions.some(q=>!['noul','choice'].includes(q.type)||q.type==='choice'&&(!q.criteria.unknown||Object.keys(q.criteria).length>8)))throw Error('Decision tool error: validate-plan / legacy cloud backend unsupported input or primitive. This is not a negative observation.')
   if(typeof cfg.reviewedManifest!=='string'||typeof cfg.evidenceDb!=='string')throw Error('Reviewed cloud decision backend unavailable.')
   command=['-B',cfg.script,'--reviewed-manifest',cfg.reviewedManifest,'--model',cfg.model,'--args',JSON.stringify(valid),'--evidence-db',cfg.evidenceDb]
   if(cfg.currentEnabled===true)command.push('--allow-current','--default-mode',cfg.defaultEvidenceMode==='current'?'current':'reviewed-replay')
   if(Array.isArray(cfg.authorizedSources))command.push('--authorized-sources',JSON.stringify(cfg.authorizedSources))
   else if(valid.worldRegion)throw Error('Decision tool error: validate-plan / authorized camera scope unavailable. This is not a negative observation.')
 }else{
   if(typeof cfg.state!=='string'||!Number.isInteger(cfg.port))throw Error('Local decision provider is not configured.')
   if(valid.worldRegion&&((cfg.provider!=='systemone-native'&&!cfg.cloudContract)||!Array.isArray(cfg.authorizedSources)||!cfg.authorizedSources.length))throw Error('Decision tool error: validate-world-plan / authorized sources unavailable. This is not a negative observation.')
   if((valid.images||valid.video)&&(!Array.isArray(cfg.authorizedSources)||!cfg.authorizedSources.length))throw Error('Decision tool error: validate-plan / authorized camera scope unavailable. This is not a negative observation.')
   if(valid.video){const t=valid.video.timeRange;if(t.durationSeconds!==undefined?(t.startAt!==undefined||t.endAt!==undefined):(!t.startAt||!t.endAt||Date.parse(t.endAt)-Date.parse(t.startAt)<1000||Date.parse(t.endAt)-Date.parse(t.startAt)>10000))throw Error('Decision tool error: validate-plan / invalid video time range. This is not a negative observation.')}
   const {evidenceMode,...localArgs}=valid
   if(evidenceMode&&evidenceMode!=='current')throw refs.invalid('For an existing local measurement provide references alone and omit evidenceMode. The legacy reviewed-replay mode is separate. No image was requested.')
   command=['-B',cfg.script,'--state',cfg.state,'--provider',cfg.provider,'--port',String(cfg.port),'--model',cfg.model,'--args',JSON.stringify(localArgs)]
   if(Array.isArray(cfg.authorizedSources))command.push('--authorized-sources',JSON.stringify(cfg.authorizedSources))
   if(typeof cfg.evidenceDb==='string'&&cfg.evidenceDb)command.push('--evidence-db',cfg.evidenceDb)
 }
 let result
 try{
   const {stdout}=await execute(cfg.python,command,{windowsHide:true,timeout:cfg.provider==='systemone-native'&&valid.images?.length>1&&valid.questions.some(q=>q.type==='box')?1800000:cfg.cloudContract?210000:cfg.provider!=='typesafe-cloud'&&cfg.localModelResidency===true?210000:65000,maxBuffer:Infinity,signal,env:{...refs.environment(cfg),HOUSEBOT_LOCAL_MODEL_RESIDENCY:cfg.provider!=='typesafe-cloud'&&cfg.localModelResidency===true?'1':'0',HOUSEBOT_DECISION_ACTOR_CONTEXT:JSON.stringify(cfg.actorContext??null)}})
   result=JSON.parse(stdout)
 }catch(error){
   let d;try{d=JSON.parse(typeof error.stdout==='string'?error.stdout:'')}catch{}
   if(d?.status==='error'){
      // Only adapter-produced bounded stage/code, never body, question text or media.
      const safe=x=>typeof x==='string'&&/^[A-Za-z0-9 _-]{1,80}$/.test(x)?x:'unavailable'
      let message='Decision tool error: '+safe(d.stage)+' / '+safe(d.code)
      if(cfg.provider==='systemone-native'&&d.stage==='read-video'&&d.code==='clip-camera-interval-expired'
        &&cfg.knowledgeV2Script&&cfg.knowledgeDb&&valid.video&&cfg.authorizedSources?.includes(valid.video.source)){
        const {source,timeRange}=valid.video
        const {startAt,endAt}=timeRange
        if(/^[A-Za-z0-9_-]{1,80}$/.test(source)&&startAt&&endAt){
          // Use a structured unavailable result. The caller rechecks the live
          // scope before releasing a reference. Exception text is intentionally stripped.
          const {historyForInterval}=require('./historical-video.cjs')
          return historyForInterval(source,startAt,endAt,
            filters=>queryKnowledge(z,filters,cfg,{signal,execute}),signal)
        }
      }
      const scope=d.allowedScope
      if(scope?.historicalOnly===true&&typeof scope.source==='string'&&/^[A-Za-z0-9_-]{1,120}$/.test(scope.source)&&Array.isArray(scope.region)&&scope.region.length===4&&scope.region.every(v=>typeof v==='number'&&v>=0&&v<=1))message+='; reviewed historical source '+scope.source+', region '+JSON.stringify(scope.region)
      if(Number.isInteger(d.httpStatus))message+='; HTTP '+d.httpStatus
      throw Error(message+'. This is not a negative observation.')
   }
   throw Error('Decision tool unavailable. This is not a negative observation.')
 }
 if(valid.references&&result.status==='unavailable')return result
 if(valid.images&&result.status==='unavailable'&&result.code==='fresh-exact-frame-unavailable'&&valid.images.some(v=>v.source===result.selectedImageUnavailable?.source)&&cfg.authorizedSources?.includes(result.selectedImageUnavailable.source))return result
 if(result.status!=='model_hypothesis'||!result.frame||!result.answers)throw Error('Decision evidence unavailable.')
 if(valid.images){
   const views=result.frame.views||[result.frame]
   result.targetObservations=Object.fromEntries(valid.questions.filter(q=>q.imageIndex!==undefined).map(q=>{
     const v=views[q.imageIndex]
     return [q.id,{imageIndex:q.imageIndex,source:v.source,observedAt:v.observedAt,timeBasis:'receiver',evidenceId:result.evidenceIds?.[q.id]}]
   }))
 }
 // Evidence-backed pin affordance, not a pin mutation or verified object center.
 const w=result.frame.worldRegion,views=result.frame.views;
 if(result.persisted===true&&result.frame.mode==='current world-region crop estimates'&&result.frame.staticCalibrationOpticallyReverified===true&&w&&Array.isArray(w.point)&&w.point.length===3&&w.point.every(Number.isFinite)&&Number.isFinite(w.radius)&&w.radius>0&&Array.isArray(views)&&views.length&&views.every(v=>v.staticWorldProjection?.alignment?.verifiedSameView===true&&v.staticWorldProjection?.geometryStatus==='current-authority-optically-reverified')){
   const suggestions=[];
   for(const q of valid.questions){
     const id=result.evidenceIds?.[q.id];
     if(typeof id!=='string'||!/^[a-f0-9]{64}$/.test(id))continue;
     const name=q.subject.trim().slice(0,120);
     if(name)suggestions.push({questionId:q.id,subject:q.subject,arguments:{name,decisionEvidenceIds:[id]}});
   }
   if(suggestions.length)result.spatialPinAffordance={tool:'pin_spatial_thing',region:{point:w.point,radius:w.radius,units:w.units,coordinateFrame:w.coordinateFrame,mapTransformSha256:w.mapTransformSha256},sources:views.map(v=>v.source),candidates:suggestions,note:'The sphere is the investigated measured map region, not a verified object center or current presence. Reuse the entity ID from get_knowledge or define_entity. Prefer entityId to creating a new name. Pass revises only for the same pin. No pin was created.'};
 }
 if(result.persisted===true&&cfg.knowledgeSyncScript&&cfg.knowledgeDb&&cfg.evidenceDb){
   // Index this exact batch. The same transaction advances an independent
   // bounded cursor over any older missed receipts, with no further inference.
   const ids=Object.values(result.evidenceIds||{})
   if(ids.length){
     const syncStart=performance.now()
     try {
       const {stdout:syncOutput}=await execute(cfg.python,['-B',cfg.knowledgeSyncScript,'--db',cfg.knowledgeDb,'--source',cfg.evidenceDb,'--ids',JSON.stringify(ids)],{windowsHide:true,timeout:10000,maxBuffer:32000,signal})
       const indexed=JSON.parse(syncOutput)
       result.knowledgeIndex={status:indexed.status,imported:indexed.imported||0,
         catchup:indexed.catchup?.status,recovered:indexed.catchup?.repaired,elapsedMs:Math.round(performance.now()-syncStart)}
     }catch(error){
       const reason=error.killed||error.code==='ETIMEDOUT'?'timeout':error.name==='AbortError'?'cancelled':'sync-error'
       result.knowledgeIndex={status:'deferred',reason,elapsedMs:Math.round(performance.now()-syncStart),note:'The native evidence persists. Ordered catch-up will revisit this batch.'}
     }
   }
 }
 const raySearchOptions=decisionRayOptions(result);
 if(raySearchOptions.length&&cfg.scanMesh)result.scanRaycastAffordance={tool:'spatial_query',options:raySearchOptions.map(v=>({...v,operation:'raycast_scan'})),note:'Cast the center ray into the existing scanned 3D mesh to get a historical approximate surface point; use the returned point to investigate or pin.'};
 describeBoxRaycasts(result,cfg.scanMesh);
 if(result.persisted&&result.boxRaycasts?.items?.some(o=>o.status==='ready-to-request')){
    result.catalog={...result.catalog,tool:'pin_spatial_thing',
      inputs:'Supply a name or entityId and native decisionEvidenceIds from result.evidenceIds. No separate ray request needed.',
      methods:{'floor-contact':'One whole upright object with visible base on the floor.',
        'scan-landmarks':'One object approximated by historical map points within its box.',
        'scan-observer':'Features seen by the nearest supporting scan camera. They may be behind the object.',
        'scan-surface':'One box, nearest historical mesh surface. Check for occlusion.',
        'matched-centers':'Two cameras showing the same stationary physical center.'},
      argument:'catalog.method',status:'optional',identityVerified:false}
 }
 if(raySearchOptions.length)result.spatialRayAffordance={tool:'spatial_query',options:raySearchOptions,note:'Optional peer-camera depth check using exact arguments. A ray alone gives direction. Current registration and map revision are rechecked by spatial_query.'};
 result.frame=agentFrameGeometry(result.frame);
 return result
}
function registerDecisionTool(mcp,catalogDefinitions,z,invoke){
 const def=definition(z)
 catalogDefinitions.push({name:def.name,description:def.description,inputSchema:def.schema,readOnly:true})
 mcp.registerTool(def.name,{description:def.description,inputSchema:def.schema,annotations:{readOnlyHint:true,destructiveHint:false,openWorldHint:false}},async(args,extra)=>{
   try{return {content:[{type:'text',text:JSON.stringify(await invoke(def.name,args,extra))}]}}
   catch{return {isError:true,content:[{type:'text',text:'Local decision evidence unavailable. This is not a negative observation.'}]}}
 })
}
function knowledgeDefinition(z){return {name:'get_knowledge',description:'Read historical evidence. Kind recordings compares stored sound measurements and interpretations. Anchor to assertionId or evidenceId, or browse by entityId, source, since and until. Named uses report earlier claims. Distinguish citations, exact shared samples and time-only matches. If delivery is paged, call this tool with the returned nextPage exactly, in this run. This continues the same result without a new observation. Kind index provides a compact page of current property summaries, relationships and assertion IDs. Use query to filter names. Use kind entities for the inventory, then kind entity with entityId for a named history and links. Kind questions retrieves stalled questions with the observations they still need. Use query for topic words or filter by entityId or predicate. Kind assertion takes assertionId to read one saved record, including any correction. Kind expectations compares filed predictions with later cited observations. Filter by entityId or predicate. Kind related accepts entityId or query to compare similar records without merging them. Kind relations filters by entityId, predicate or relationTarget and shows observed vs estimated times. Kind scenes returns stored descriptions with citations. Optional query matches all words in an answer for the selected source and period. Reuse nextPage unchanged when available, otherwise follow nextOffset with offset. Kind citations takes evidenceId. Kind search takes query. Add entityId, source, dates or offset for complete chronological keyword pages. A source filter includes joint inputs. Ranked hits offer keywordHistory to start at the newest match. Kind decision (default) retrieves typed judgments. source includes any camera shown in the input. targetSource returns only judgments aimed at a specific still from that camera. Subject and attribute are exact wording filters. Its evidenceId accepts a native decision ID or the same receipt’s world citation ID. A source can be part of a joint judgment. Use offset to begin or follow nextPage. For index and entities, entityId focuses the same record. Kind core reads objectives. Kind count counts archived receipts. Kind activities reads dated events, durations, coverage, regions or series. A read never takes a new observation.',
 schema:{targetSource:z.string().min(1).max(120).optional().describe('For decision only. Select the camera targeted by the question. A joint question without a selected image is excluded.'),detail:z.enum(['brief','full']).optional().describe('Scheduled index, questions, inventory, entity and search default to brief. Full index includes every property summary and link ID. Full questions includes all wordings and comparison leads. Scenes default to full. Use fullRead for details.'),kind:z.enum(['decision','core','search','entity','count','activities','relations','entities','citations','scenes','related','expectations','assertion','index','questions','recordings','page']).optional(),pageToken:z.string().min(1).optional().describe('For kind page only, use the token from nextPage.'),entityId:z.string().min(1).max(200).optional().describe('For kind entity pass the returned entityId here. Also accepted for relations.'),assertionId:z.string().regex(/^[a-f0-9]{64}$/).optional().describe('Exact stored record for kind assertion.'),forecastId:z.string().regex(/^[a-f0-9]{64}$/).optional().describe('For expectations, page through later observations from the same sensors for this forecast assertion ID, regardless of entity labels.'),includeCorrected:z.boolean().optional().describe('For entity include withdrawn claims and their corrections.'),placement:z.enum(['missing','compatible','incompatible','unresolved']).optional().describe('For entities, filter labels with no pin, a compatible pin, outdated geometry, or an unresolved placement.'),decisionThroughId:z.string().regex(/^[a-f0-9]{64}$/).optional(),afterEvidenceId:z.string().regex(/^[a-f0-9]{64}$/).optional().describe('Scenes and decisions. Copy nextPage unchanged to continue the same history as new observations arrive.'),uncitedOnly:z.boolean().optional().describe('For scenes, select descriptions not yet cited by a named claim.'),source:z.string().min(1).optional(),evidenceId:z.string().regex(/^[a-f0-9]{64}$/).optional(),entityType:z.enum(['physical','nonphysical']).optional(),subject:z.string().min(1).max(400).optional(),attribute:z.string().min(1).max(400).optional(),since:z.string().datetime({offset:true}).optional(),until:z.string().datetime({offset:true}).optional(),asof:z.string().datetime({offset:true}).optional(),knownAt:z.string().datetime({offset:true}).optional(),relationTarget:z.string().min(1).max(200).optional(),predicate:z.string().min(1).max(160).optional(),direction:z.enum(['outgoing','incoming','both']).optional(),offset:z.number().int().nonnegative().optional(),mode:z.enum(['taxonomy','series','events','durations','coverage','regions']).optional(),eventType:z.string().min(1).max(120).optional(),timezone:z.string().min(1).max(100).optional(),bucket:z.enum(['day','week','month','year']).optional(),query:z.string().min(1).max(400).optional().describe('Search text or inventory name filter.'),entity:z.string().min(1).max(200).optional().describe('Exact name or ID for entity or relations. Use this or entityId.'),limit:z.number().int().min(1).max(50).optional()}}}
async function queryKnowledge(z,args,cfg,{signal,execute=exec}={}){
 if(args?.kind==='activities'&&args?.mode==='occupancy')return {status:'unavailable',kind:'activities',mode:'occupancy',note:occupancyView.note}
 const def=knowledgeDefinition(z);
 if((args?.kind||'decision')==='decision')def.schema.senseRequestId=z.string().regex(/^[a-f0-9]{64}$/).optional();
 const valid=z.object(def.schema).strict().parse(args)
 if(!cfg||typeof cfg.python!=='string')throw Error('Local evidence ledger is not configured.')
 delete valid.detail
 const kind=valid.kind||'decision'
 if(kind==='decision'){
   const {kind:_,...legacy}=valid
   const fields=['subject','attribute','since','until','limit','evidenceId','senseRequestId','afterEvidenceId','decisionThroughId','offset','source','targetSource']
   if([valid.source,valid.targetSource].some(s=>s&&!require('./sensory-tools.cjs').grant(cfg).includes(s)))
      throw Object.assign(Error('This source is unavailable in the current scope.'),{code:'HOUSEBOT_QUERY_ERROR',reason:'source-unavailable'})
   const extras=Object.keys(legacy).filter(k=>!fields.includes(k))
   if(extras.length)throw Object.assign(Error('For decision use source, targetSource, exact subject, attribute, evidenceId, since, until, offset, limit or the returned nextPage. For keywords use kind search with query. For a time window across sensors use sense_history.'),{code:'HOUSEBOT_QUERY_ERROR',reason:'wrong-fields',diagnostics:{unsupportedKeys:extras.filter(k=>Object.hasOwn(def.schema,k))}})
   if(typeof cfg.knowledgeScript!=='string'||typeof cfg.evidenceDb!=='string')throw Error('Invalid decision query.')
   // The measurement protocol already knows this one exact alias. Resolve
   // before applying the requested filters in the selected decision store.
   // No search by subject, camera time or approximate content is involved.
   if(legacy.evidenceId&&cfg.knowledgeDb){
     const {decisionIds}=require('./measurement-protocol.cjs')
     const [nativeId]=decisionIds(cfg.knowledgeDb,[legacy.evidenceId])
     if(/^[a-f0-9]{64}$/.test(nativeId))legacy.evidenceId=nativeId
   }
   if(legacy.senseRequestId&&legacy.evidenceId)throw Object.assign(Error('Choose evidenceId or senseRequestId.'),{code:'HOUSEBOT_QUERY_ERROR',reason:'wrong-fields'});
   const scope=cfg.state&&cfg.provider==='systemone-native'&&
     require('node:path').basename(cfg.knowledgeScript)==='knowledge_query.py'&&Array.isArray(cfg.authorizedSources)?
       ['--state',cfg.state,'--allowed-sources',JSON.stringify(require('./sensory-tools.cjs').grant(cfg))]:[];
   const {stdout}=await execute(cfg.python,['-B',cfg.knowledgeScript,'--db',cfg.evidenceDb,'--args',JSON.stringify(legacy),...scope],{windowsHide:true,timeout:10000,maxBuffer:Infinity,signal})
   const result=JSON.parse(stdout);if(!['ok','unavailable'].includes(result.status)||!Array.isArray(result.observations))throw Error('Knowledge query unavailable.');result.observations=result.observations.map(o=>o?.frame?{...o,frame:agentFrameGeometry(o.frame)}:o);return occupancyView.knowledge(result)
 }
 if(kind==='activities'){
   if(Object.keys(valid).some(k=>!['kind','mode','eventType','since','until','timezone','bucket','limit'].includes(k))||typeof cfg.state!=='string')throw Error('Invalid activities query.')
   const path=require('node:path'),mode=valid.mode||'series';
   const command=['-B',path.resolve(cfg.state,'..','src','housebot','world','living_stats.py'),'--state',cfg.state,'--action','query','--kind',mode,'--event',valid.eventType||'all','--timezone',valid.timezone||'America/New_York','--bucket',valid.bucket||'day','--limit',String(valid.limit||50)]
   if(valid.since)command.push('--start',valid.since)
   if(valid.until)command.push('--end',valid.until)
   const {stdout}=await execute(cfg.python,command,{windowsHide:true,timeout:10000,maxBuffer:1024000,signal})
   const result=JSON.parse(stdout);if(result.schema!==1||result.kind!==mode)throw Error('Activities archive unavailable.')
   return occupancyView.knowledge({...result,status:'ok',kind:'activities',mode})
 }
 if(typeof cfg.knowledgeV2Script!=='string'||typeof cfg.knowledgeDb!=='string')throw Error('Derived memory unavailable.')
 const permitted={recordings:['kind','entity','assertionId','evidenceId','source','since','until','asof','knownAt','limit','offset'],questions:['kind','entity','query','predicate','asof','knownAt','limit','offset'],index:['kind','entity','query','entityType','placement','asof','knownAt','limit','offset'],assertion:['kind','assertionId','asof','knownAt','limit'],expectations:['kind','entity','forecastId','predicate','asof','knownAt','limit','offset'],related:['kind','query','entity','entityType','asof','knownAt','limit','offset'],scenes:['kind','source','query','afterEvidenceId','uncitedOnly','evidenceId','since','until','asof','knownAt','offset','limit'],citations:['kind','evidenceId','asof','knownAt','offset','limit'],core:['kind','limit'],search:['kind','query','entity','source','since','until','asof','knownAt','offset','limit'],entity:['kind','entity','predicate','includeCorrected','asof','knownAt','limit','offset'],entities:['kind','entity','query','entityType','placement','limit','offset','asof','knownAt'],count:['kind','since','until'],relations:['kind','entity','relationTarget','predicate','direction','since','until','asof','knownAt','offset','limit']}
 const fail=(reason,message)=>Object.assign(Error(message),{code:'HOUSEBOT_QUERY_ERROR',reason})
 if(kind==='index'||kind==='entities'||kind==='recordings'||kind==='entity'||kind==='relations'||kind==='related'||kind==='search'||kind==='expectations'||kind==='questions'){
   const keys=kind==='entity'?['entityId','entity','query']:['entityId','entity']
   const identifiers=new Set(keys.map(k=>valid[k]).filter(x=>x!==undefined))
   if(identifiers.size>1)throw fail('conflicting-identifiers','Supply just one exact subject name or ID.')
   if(identifiers.size)valid.entity=[...identifiers][0]
   delete valid.entityId
   if(kind==='entity')delete valid.query
 }
 if(kind==='recordings'&&valid.evidenceId&&valid.assertionId)throw fail('recording-anchor','For recordings choose one evidenceId or assertionId as the reference.')
 if(kind==='related'&&!!valid.entity===!!valid.query)throw fail('related-key','For related, supply an entityId or a query, one at a time.')
 const required={assertion:'assertionId',entity:'entity',citations:'evidenceId',search:'query'}[kind]
 if(required&&!valid[required])throw fail('missing-field',kind==='entity'?'Supply entityId from kind entities or the exact name in entity. For an inventory use kind entities.':'For '+kind+' supply '+required+'.')
 const extras=Object.keys(valid).filter(k=>!permitted[kind].includes(k))
 if(extras.length)throw Object.assign(fail('wrong-fields','For '+kind+' omit '+extras.join(', ')+'. Accepted fields are '+permitted[kind].join(', ')+'.'),{
   diagnostics:{unsupportedKeys:extras.filter(k=>Object.hasOwn(def.schema,k))}
 })
 if(valid.since&&valid.until&&Date.parse(valid.since)>Date.parse(valid.until))throw fail('time-range','The start must be at or before the end.')
 let stdout
 try{
   const response=await execute(cfg.python,['-B',cfg.knowledgeV2Script,'--db',cfg.knowledgeDb,'--args',JSON.stringify(valid)],{windowsHide:true,timeout:10000,maxBuffer:Infinity,signal,env:require('./sensory-tools.cjs').environment(cfg)})
   stdout=response.stdout
 }catch(error){
   if(error.code==='ERR_CHILD_PROCESS_STDIO_MAXBUFFER')throw fail('response-size','The result exceeded the local response buffer. Use smaller pages and follow offsets.')
   if(error.killed||error.code==='ETIMEDOUT')throw fail('deadline','The ledger read timed out before returning records.')
   let name,locations
   try{
     const reply=JSON.parse(error.stdout)
     name=reply.error
     if(Array.isArray(reply.locations))locations=reply.locations.filter(v=>typeof v==='string'&&/^[a-z_0-9]{1,60}:\d{1,6}$/.test(v)).slice(-3)
   }catch{}
   const reason=['KeyError','ValueError','TypeError','OperationalError','DatabaseError','AttributeError','ProgrammingError','ImportError'].includes(name)?name:'adapter'
   throw Object.assign(fail(reason,'The ledger could not complete the '+kind+' read ('+reason+').'),{diagnostics:{locations}})
 }
 const result=JSON.parse(stdout);if(!['ok','unavailable'].includes(result.status))throw Error('Derived memory unavailable.');return occupancyView.knowledge(result)
}
function proposalDefinition(z){
 return {name:'propose_knowledge',description:'Supply entity, predicate and evidenceIds. For a property include value. For a relationship include relationTarget and keep any detail or uncertainty in value. Both fields can travel together. For withdrawal without a replacement, send only withdrawal. commitCheck verifies the stored claim and links using a second connection. Use its read field for the exact record. Reuse an existing entity ID and stable predicate. To create a new subject and its first claim together, pass a name in entity and specify entityType. Omit scope for general observations. Use a stable scope only for genuinely different conditions. Observation times default to the cited samples. Supply observedRange only to narrow them, observedEndAt for an evidenced ending, or expectedDurationSeconds from the last observation or expectedExpiryAt for a forecast. Forecasts and unknown gaps never establish present state. Previous assertions remain available.',
   schema:{
     withdrawal:z.object({assertionId:z.string().regex(/^[a-f0-9]{64}$/),reason:z.string().trim().min(1)}).strict().optional()
       .describe('Withdraw a mistaken claim by exact ID with no replacement. Send this field alone. Keeps earlier evidence and history. For a later change in the world, record a new observation instead.'),
     entity:z.string().min(1).max(200).optional().describe('Subject of the assertion. A relationship reads subject, predicate, target in that order.'),
     entityType:z.enum(['physical','nonphysical']).optional().describe('Explicitly define the named subject if missing. Omit for an existing ID.'),
     relationTargetType:z.enum(['physical','nonphysical']).optional().describe('Explicitly define a named relationship target if missing.'),
     openQuestion:z.object({question:z.string().trim().min(1),nextEvidence:z.string().trim().min(1)}).strict().optional()
       .describe('Optional unresolved question tied to this claim and what different evidence could settle it. Check existing questions before opening another.'),
     resolvesQuestionId:z.string().regex(/^[a-f0-9]{64}$/).optional()
       .describe('Supply the questionId from the shared open list only when this supported claim answers it.'),
     correctsAssertionId:z.string().regex(/^[a-f0-9]{64}$/).optional().describe('For a mistaken interpretation, supply the old assertion ID with a complete replacement. Use an ordinary proposal for a later change in the world.'),
     predicate:z.string().trim().min(1).max(160).optional().describe('Stable property or relationship. Reuse the existing wording.'),
     scope:z.string().trim().min(1).max(160).optional().describe('Defaults to general. Distinguish persistent conditions only. Put times, source details and caveats in the evidence or value.'),
     value:z.unknown().optional().describe('The property value, or optional supporting detail and uncertainty for a relationship.'),
     relationTarget:z.string().min(1).max(200).optional().describe('Second entity name or ID. Makes the directed relationship retrievable from either end. Use a predicate that fits the evidence, including a view-specific relationship when only that is known.'),
     observedRange:z.object({startAt:z.string().datetime({offset:true}),endAt:z.string().datetime({offset:true})}).strict().optional(),
     observedEndAt:z.string().datetime({offset:true}).optional()
       .describe('Only when a cited observation shows the event or state ending at a known time. The sample boundary is already recorded. For a change known only within the clip use observedChange.'),
     endEvidence:z.object({
       description:z.string().trim().min(1),evidenceId:z.string().regex(/^[a-f0-9]{64}$/).optional(),
       source:z.string().trim().min(1).optional()
     }).strict().optional().describe('With observedEndAt, state what visibly or audibly ended. Identify the evidenceId and source when more than one covers that instant. Without this basis a time is only a reported endpoint.'),
     observedChange:z.object({
       kind:z.enum(['start','end','change']),description:z.string().trim().min(1),
       evidenceId:z.string().regex(/^[a-f0-9]{64}$/).optional(),
       source:z.string().trim().min(1).optional()
     }).strict().optional().describe('For a transition reported within a clip, describe what started, ended or changed. Pick evidenceId when citing several receipts, and source when multiple channels are present. Times come from the delivered samples. This does not end the whole activity.'),
     expectation:z.object({prediction:z.string().trim().min(1),basis:z.string().trim().min(1)}).strict().optional()
       .describe('Optional. A specific outcome a later observation could challenge, and why. Omit when declining to predict. Put limitations and the actual observation in value.'),
     expectedDurationSeconds:z.number().finite().positive().optional(),
     expectedExpiryAt:z.string().datetime({offset:true}).optional(),
     evidenceIds:z.array(z.string().regex(/^[a-f0-9]{64}$/)).min(1).max(16).optional()
   }}
}
function proposalError(reason,category){
 return Object.assign(Error(reason),{code:'HOUSEBOT_PROPOSAL_VALIDATION',...(category?{reason:category}:{})})
}
async function queryProposal(z,args,cfg,{signal,execute=exec}={}){
 const refTools=require('./sensory-tools.cjs')
 const valid=z.object({...proposalDefinition(z).schema,artifactLinks:refTools.linkSchema(z)}).strict().parse(args)
 if(valid.artifactLinks?.some(x=>(x.role==='contradicts')!==!!x.targetAssertionId))throw proposalError('Use targetAssertionId only for contradicts. Each contradiction needs that ID.')
 if(!cfg?.knowledgeProposalsEnabled||typeof cfg.knowledgeProposalScript!=='string'||typeof cfg.knowledgeDb!=='string')throw Error('Knowledge proposals not configured.')
 const typed=valid.relationTarget!==undefined
 if(valid.expectedDurationSeconds!==undefined&&valid.expectedExpiryAt!==undefined)throw proposalError('Choose a duration or an expiry.')
 if(valid.withdrawal&&Object.keys(valid).length!==1)throw proposalError('Send withdrawal alone without a new proposal.')
 if(!valid.withdrawal&&(!valid.entity||!valid.predicate||(!valid.evidenceIds?.length&&!valid.artifactLinks?.length)))throw proposalError('A claim requires entity, predicate and evidenceIds.')
 if(!valid.withdrawal&&!typed&&!Object.hasOwn(valid,'value'))throw proposalError('A property requires a value.')
 if(valid.value!==undefined&&JSON.stringify(valid.value).length>4000)throw proposalError('The encoded value exceeds 4000 characters.')
 let stdout
 try {
   const response=await execute(cfg.python,['-B',cfg.knowledgeProposalScript,'--db',cfg.knowledgeDb,'--args',JSON.stringify(valid)],{windowsHide:true,timeout:10000,maxBuffer:Infinity,signal,env:refTools.environment(cfg)})
   stdout=response.stdout
 }catch(error){
   let reason
   try{reason=JSON.parse(error.stdout).reason}catch{}
   if(reason==='artifact is not bound to the cited evidence')
     throw proposalError('The artifact and the supplied evidenceId belong to different measurements. For a link, use that artifact’s own evidenceId or omit its nested evidenceId and let the registry resolve it. Cite other judgments in the claim-level evidenceIds.','artifact-citation-mismatch');
   if(reason==='artifact unavailable for this source and time')
     throw proposalError('The artifact is unavailable in this source and time scope. Resolve its original request with sense_reference and use the artifactId from the correct observation.','artifact-unavailable');
   if(reason==='select one cited receipt for this change')
     throw proposalError('Set observedChange.evidenceId to one of the cited receipts containing the sampled interval. A temporal judgment can carry the interval. Individual still artifacts provide no interval.','change-evidence-selector');
   if(reason==='select a single source with a delivered interval for this change')
     throw proposalError('Set observedChange.source to the camera or microphone in that evidence’s delivered samples. Use a receipt carrying a sampled interval. One image provides only one instant.','change-source-window');
   if(reason==='the change window must lie within the selected observation range')
     throw proposalError('The chosen receipt’s sampled change window falls outside observedRange. Where supported by the cited evidence, include that window or omit observedRange to use the delivered samples.','change-window-outside-observation');
   if(typeof reason==='string'&&/^[A-Za-z ]{1,110}$/.test(reason))throw proposalError(reason+'.')
   throw Error('Knowledge proposal unavailable.')
 }
 const result=JSON.parse(stdout);if(!['proposed','corrected','withdrawn'].includes(result.status))throw Error('Knowledge proposal unavailable.');return result
}
function entityDefinition(z){return {name:'define_entity',description:'Define or resolve a durable named physical or nonphysical world entity in the common knowledge collection. Any named entity can have an evidence-backed location that changes over time. Keep a stable name across samples. A new photo does not require a new subject. Record a possible sighting against a plausible existing entity with uncertainty in value. Use a new physical entity for a distinguishable object. A nonphysical entity may be music, a displayed graphic, a concept or an event. Use stable predicate and scope labels across repeated observations. Use the ID of the returned entity for propose_knowledge relations and assertions; pin_spatial_thing can attach a supported location using the same ID. This action creates a name/identity handle, not a claim of current presence. Resolve existing entities with get_knowledge kind entities first.',schema:{name:z.string().trim().min(1).max(120),entityType:z.enum(['physical','nonphysical'])}}}
async function queryEntity(z,args,cfg,{signal,execute=exec}={}){const valid=z.object(entityDefinition(z).schema).strict().parse(args);if(!cfg.knowledgeProposalsEnabled||!cfg.knowledgeProposalScript||!cfg.knowledgeDb)throw Error('World entity definition not configured.');const path=require('node:path');const {stdout}=await execute(cfg.python,['-B',path.join(path.dirname(cfg.knowledgeProposalScript),'world_entities.py'),'--db',cfg.knowledgeDb,'--args',JSON.stringify(valid)],{windowsHide:true,timeout:10000,maxBuffer:100000,signal});return JSON.parse(stdout)}
module.exports={definition,queryDecision,registerDecisionTool,knowledgeDefinition,queryKnowledge,proposalDefinition,queryProposal,entityDefinition,queryEntity}
