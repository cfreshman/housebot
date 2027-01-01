const {execFile}=require('node:child_process');
const {promisify}=require('node:util');
const exec=promisify(execFile);
function definition(z){
 const xyz=z.array(z.number().finite()).length(3),uv=z.array(z.number().min(0).max(1)).length(2);
 const source=z.string().min(1).max(120),anchor=z.union([z.string().min(1).max(160),xyz]),ref=z.union([z.string().min(1).max(160),z.object({point:xyz,radius:z.number().finite().nonnegative().optional()}).strict()]);
 return {name:'spatial_query',description:'Query geometry measured from the scanned 3D reconstruction of the physical room, in Station display coordinates. The scan records historical surfaces and can guide live investigations and approximate localization. No image upload or new model call. A geometryId from a retained mask or Box can be used directly for ray_search or raycast_scan. A mask uses an occupied interior pixel on the original frame. compare_boxes takes decisionEvidenceIds with two native Box IDs from ask_decision. For one camera it compares parent-image regions. Across calibrated cameras, commonPoint.status tests whether a single point could fit both boxes. A conditional-outer-bound can include commonPoint.searchRegion for a worldRegion follow-up. Its center is a search aid only. Disjoint-under-model rules out a common point under these projections and margins. No identity, contact, movement or synchronization is established. raycast_scan casts a single center ray from an image point (uv), crop (region), or exact decisionEvidenceId (a Box uses its center), into the actual scanned 3D triangle mesh and returns the first historical surface point; choose your radius for follow-up worldRegion queries. anchors lists measured historical geometry and provisional object hypotheses. Omit limit for the whole list, or set limit and follow nextPage with integer offset. resolve_crop projects a current authorized camera crop into a calibrated ray cone with historical map/surface candidates (not object depth), relation computes distance/displacement from measured anchor IDs or XYZ and left/right/front/back only with explicit camera viewpoint or forward XYZ, ray_search returns bounded candidate depth intervals and projected peer crops, refining from a trusted rayReceiptId or corroboratingRayReceiptId; current source/region, prior rayReceiptId, or prior decisionEvidenceId is required (select source if multi-view; exact retained crop and optics, no fresh frame substitution), and no raw bytes are stored. match_points conditionally triangulates corresponding normalized points in two or more independently verified current camera views. Matching identity, simultaneous exposure and occlusion are NOT established. room_layout returns measured outlines and named/provisional anchors; qualitative_relation compares closer_to, between, across, nearby, above or inside using known regions and uncertainty; relative_region proposes offset search sphere from explicit anchor/direction. No semantic containment or exact object depth inferred. Map units unscaled; compass unknown. Use current registration and caveats, not assumed coordinates.',schema:{
 operation:z.enum(['anchors','resolve_crop','relation','match_points','ray_search','room_layout','qualitative_relation','relative_region','raycast_scan','compare_boxes']),
 source:source.optional(),uv:uv.optional(),region:z.array(z.number().min(0).max(1)).length(4).optional(),
 from:anchor.optional(),to:anchor.optional(),viewpoint:ref.optional(),forward:xyz.optional(),
 geometryId:z.string().regex(/^[a-f0-9]{64}$/).optional(),
 decisionEvidenceIds:z.array(z.string().regex(/^[a-f0-9]{64}$/)).length(2).optional(),
 decisionEvidenceId:z.string().regex(/^[a-f0-9]{64}$/).optional(),rayReceiptId:z.string().regex(/^[a-f0-9]{64}$/).optional(),corroboratingRayReceiptId:z.string().regex(/^[a-f0-9]{64}$/).optional(),depthInterval:z.array(z.number().finite().positive()).length(2).optional(),count:z.number().int().min(2).max(6).optional(),
 limit:z.number().int().min(1).max(50).optional(),relationKind:z.enum(['closer_to','between','across','nearby','above','inside']).optional(),a:ref.optional(),b:ref.optional(),reference:ref.optional(),distanceThreshold:z.number().finite().nonnegative().optional(),spanFraction:z.number().min(0).max(1).optional(),anchor:ref.optional(),direction:z.enum(['above','below','toward','away','left-when-facing','right-when-facing']).optional(),offset:z.number().finite().nonnegative().optional(),radius:z.number().finite().nonnegative().optional(),facing:ref.optional(),
 observations:z.array(z.object({source,uv,matchingEvidence:z.string().max(400).optional()}).strict()).min(2).max(8).optional()
 }};
}
async function query(z,args,cfg,{signal,execute=exec}={}){
 const {record,classify}=require('./spatial-feedback.cjs');
 const began=Date.now();
 let stage='validate',operation='unknown',unsupported,basis;
 try{
 const fields=definition(z).schema;
 const valid=z.object(fields).strict().parse(args);
 operation=valid.operation;
 if(['raycast_scan','ray_search'].includes(operation))
   basis=(valid.decisionEvidenceId||valid.geometryId)?'decision':valid.rayReceiptId?'retained-ray':'current';
 const allowed=new Set(cfg.authorizedSources||[]);
 const check=s=>{if(!allowed.has(s))throw Error('Unauthorized camera source.')};
 const keys={compare_boxes:['operation','decisionEvidenceIds'],anchors:['operation','limit','offset'],resolve_crop:['operation','source','region'],relation:['operation','from','to','viewpoint','forward'],match_points:['operation','observations'],ray_search:['operation','geometryId','source','region','rayReceiptId','decisionEvidenceId','corroboratingRayReceiptId','depthInterval','count'],room_layout:['operation','limit'],qualitative_relation:['operation','relationKind','a','b','reference','distanceThreshold','spanFraction'],relative_region:['operation','anchor','direction','offset','radius','viewpoint','facing'],raycast_scan:['operation','geometryId','source','region','uv','decisionEvidenceId']}[valid.operation];
 // The schema is shared across operations. Name a conflicting schema
 // field without echoing a tool-supplied key, ID or value.
 unsupported=Object.keys(fields).find(k=>Object.hasOwn(valid,k)&&!keys.includes(k));
 if(unsupported)throw Error('Unexpected query argument.');
 if(valid.operation==='anchors'&&valid.offset!==undefined&&!Number.isSafeInteger(valid.offset))throw Error('Unexpected query argument.');
 if(valid.operation==='compare_boxes'&&!valid.decisionEvidenceIds)throw Error('Provide two Box receipts.');
 if(valid.operation==='resolve_crop'){if(!valid.source||!valid.region||valid.region[0]>=valid.region[2]||valid.region[1]>=valid.region[3])throw Error('Ordered camera crop required.');check(valid.source)}
 if(valid.operation==='relation'){
  if(valid.from===undefined||valid.to===undefined||valid.viewpoint!==undefined&&valid.forward!==undefined)throw Error('Relation requires two anchors and at most one viewpoint.');
  for(const a of [valid.from,valid.to,valid.viewpoint])if(typeof a==='string'&&a.startsWith('camera:'))check(a.slice(7));
 }
 if(valid.operation==='match_points'){if(!valid.observations||new Set(valid.observations.map(x=>x.source)).size!==valid.observations.length)throw Error('Distinct authorized source observations required.');for(const o of valid.observations)check(o.source)}
 if(valid.operation==='raycast_scan'){if(valid.geometryId||valid.decisionEvidenceId){if(valid.geometryId&&valid.decisionEvidenceId)throw Error('Unexpected query argument.');if(valid.region||valid.uv)throw Error('Decision receipt supplies the center point.');if(valid.source)check(valid.source)}else{if(!valid.source||!!valid.region===!!valid.uv)throw Error('Provide an authorized source and one image point or crop.');check(valid.source)}}
 if(valid.operation==='ray_search'){if(valid.geometryId||valid.decisionEvidenceId){if(valid.geometryId&&valid.decisionEvidenceId)throw Error('Unexpected query argument.');if(valid.region||valid.rayReceiptId)throw Error('Decision receipt supplies exact crop.');if(valid.source)check(valid.source)}else if(valid.rayReceiptId){if(valid.source||valid.region)throw Error('Choose a prior ray receipt or a current crop.')}else{if(!valid.source||!valid.region||valid.region[0]>=valid.region[2]||valid.region[1]>=valid.region[3])throw Error('Ordered camera crop required.');check(valid.source)}if(valid.depthInterval&&valid.depthInterval[1]<=valid.depthInterval[0])throw Error('Ordered depth interval required.')}
 if(!cfg.python||!cfg.state||!cfg.spatialQueryScript)throw Error('Spatial query not configured.');
 const qualitative=['room_layout','qualitative_relation','relative_region'].includes(valid.operation);
 if(qualitative){if(!cfg.spatialQualitativeScript||!cfg.knowledgeDb)throw Error('Qualitative spatial queries unavailable.');for(const ref of [valid.a,valid.b,valid.reference,valid.anchor,valid.viewpoint,valid.facing])if(typeof ref==='string'&&ref.startsWith('camera:'))check(ref.slice(7));}
 const command=['-B',qualitative?cfg.spatialQualitativeScript:cfg.spatialQueryScript,'--state',cfg.state,'--args',JSON.stringify(valid)];
 if(qualitative)command.push('--db',cfg.knowledgeDb,'--allowed-sources',JSON.stringify([...allowed]));
 if(!qualitative&&cfg.spatialQueryScript.endsWith('spatial_query_dispatch.py')){command.push('--allowed-sources',JSON.stringify([...allowed]));if(valid.geometryId||valid.decisionEvidenceId||valid.operation==='compare_boxes')command.push('--decision-dbs',JSON.stringify([...new Set([cfg.evidenceDb,...Object.values(cfg.backends||{}).map(b=>b.evidenceDb)].filter(v=>typeof v==='string'))]));if(valid.operation==='raycast_scan'||(valid.operation==='ray_search'&&cfg.scanMesh)){if(!cfg.scanMesh)throw Error('No current scanned mesh configured.');command.push('--scan-mesh',JSON.stringify(cfg.scanMesh));}}
 stage='compute';
 const {stdout}=await execute(cfg.python,command,{windowsHide:true,timeout:15000,maxBuffer:256000,signal});
 stage='decode';
 const result=JSON.parse(stdout);
 if(result?.operation!==valid.operation||result.schema!==1)throw Error('Unexpected spatial evidence.');
 if(valid.operation==='anchors'&&Array.isArray(result.anchors))result.anchors=result.anchors.filter(a=>typeof a.id!=='string'||!a.id.startsWith('camera:')||allowed.has(a.id.slice(7)));
 record(cfg,operation,'complete',null,began);
 return result;
 }catch(error){
   const code=unsupported?'remove '+unsupported+' for '+operation:classify(error,stage);
   record(cfg,operation,stage,code,began,basis);
   if(code==='cancelled')throw error;
   // Only the closed feedback vocabulary can pass the existing host parser.
   throw Error('Decision tool error: spatial_query '+stage+' / '+code+'. This is not a negative observation.');
 }
}
module.exports={definition,query};
