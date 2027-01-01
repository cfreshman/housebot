'use strict';
// The selection is chosen by the agent. The judgment and geometry paths are
// the same ones used by ask_decision and pin_spatial_thing. This tool does
// not create an entity, enter a claim or move an existing pin.
const {resolve,dirname}=require('node:path');
const {spawn}=require('node:child_process');
const {existsSync}=require('node:fs');
const {DatabaseSync}=require('node:sqlite');
const direct=require('./discovery-query.cjs');
const matchCount=require('./visible-matches.cjs');
const hex=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x);
const distinct=xs=>[...new Set(xs)];
const visible=new Set(['standing','visible','partial']);
const problem=message=>Object.assign(Error(message),{code:'POSITION_INPUT'});
function script(cfg){return resolve(dirname(cfg.script),'best_position_object.py')}
function available(cfg){return !!(cfg.provider==='systemone-native'&&cfg.script&&cfg.state&&cfg.evidenceDb&&existsSync(script(cfg)))}
function definition(z){
 return {name:'best_position_object',description:'Where is a specific physical thing? Give its description and the camera names to inspect. This one call distinguishes zero, one, multiple or unclear visible matches and requests a Box on each selected camera, casts calibrated rays into the scanned room, compares views and returns a recommended estimate with exact pin_spatial_thing arguments. One camera can suffice. Leave out cameras to try all authorized views. Use geometryId for a single original segmentation mask, or decisionEvidenceIds for measured boxes. Both use retained observations. An annotated overlay can inform identity, but the mask geometry supplies its original camera ray. For custom boxes check sameImageJudgments before using conditionalPosition. This returns evidence and a proposal. Call the pin tool to save a position you accept.',schema:{
   description:z.string().trim().min(1).describe('Describe the object in as much detail as you can, including appearance, distinguishing parts and nearby landmarks.'),
   cameras:z.array(z.string().trim().min(1)).min(1).optional().describe('Exact camera names from sense_capabilities. Use one or several.'),
   name:z.string().trim().min(1).max(120).optional().describe('Short stable name for the proposed pin, if already chosen.'),
   entityId:z.string().trim().min(1).max(200).optional().describe('Existing entity ID or entityRef. An optional name must refer to that same record.'),
   geometryId:z.string().regex(/^[a-f0-9]{64}$/).optional().describe('Exact mask geometryId from sense_segment. Choose it alone, without decisionEvidenceIds. Estimates geometry, not identity.'),
   decisionEvidenceIds:z.array(z.string().regex(/^[a-f0-9]{64}$/)).min(1).optional().describe('Optional native or linked world Box IDs from prior questions about this object. Explicit replay only. No new images when supplied.')
 }};
}
function plan(description,cameras){
 const tail=description.length>400;
 const subject=tail?'The object described by targetDescription in the supplied context':description;
 const images=cameras.map(source=>({source}));
 const questions=images.map((_,i)=>({type:'locate',subject,id:'object_'+i,...(images.length>1?{imageIndex:i}:{})}));
 const compiled=direct.compile({images,questions,...(tail?{state:{targetDescription:description}}:{})});
 return compiled;
}
async function acquire(args,cameras,judge,signal){
 const ids=[],catalog=[],problems=[],sessions=[],inputs=[],rawViews=[],evidenceIds={};
 const batch=async names=>{
   signal?.throwIfAborted();
   const request=plan(args.description,names);
   let result;
   try{result=await judge(request.args)}
   catch(error){
     signal?.throwIfAborted();
     // A failed image selection has not requested inference. Isolate the
     // missing source without asking twice about a successful selection.
     const unread=/^Decision tool error: (read-selected-images|verify-selected-images|crop-selected-images) \/ /.test(error.message);
     if(unread&&names.length>1){
       const m=Math.floor(names.length/2);await batch(names.slice(0,m));await batch(names.slice(m));return;
     }
     for(const source of names)problems.push({source,status:'unavailable',reason:unread?'Current image not available.':'Decision request did not produce a usable receipt.'});
     return;
   }
   const views=result.frame?.views?.length?result.frame.views:[result.frame];
   if(result.persisted!==true||result.status!=='model_hypothesis'||views.length!==names.length){
     for(const source of names)problems.push({source,status:'unavailable',reason:'No complete stored selection.'});
     return;
   }
   const receipt=result.sensoryReceipt;
   if(receipt?.senseRequestId)sessions.push(receipt.senseRequestId);
   const rows=direct.summarize(request.pairs,result)?.results||[];
   for(let i=0;i<names.length;i++){
     const source=names[i],row=rows[i],frame=views[i];
     if(!frame||frame.source!==source||!frame.observedAt||!frame.sha256||!row||row.status!=='judged'||!hex(row.boxDecisionId)||!hex(row.visibilityDecisionId)){
       problems.push({source,status:'unavailable',reason:'The selected view could not be bound to both questions.'});continue
     }
     const bx=result.answers[row.boxId],vx=result.answers[row.visibility];
     if((bx.imageIndex!==undefined&&bx.imageIndex!==i)||(vx.imageIndex!==undefined&&vx.imageIndex!==i)){
       problems.push({source,status:'unavailable',reason:'Question points to a different input.'});continue;
     }
     rawViews.push({source,observedAt:frame.observedAt,askedAbout:args.description,recognition:row.appearance,visibleMatches:row.visibleMatches,
       probabilities:row.probabilities,box:row.bounds,boxDecisionId:row.boxDecisionId,visibilityDecisionId:row.visibilityDecisionId,
       choiceInputs:names,frameHash:frame.sha256,senseRequestId:receipt?.senseRequestId,geometryStatus:'image-only',
       geometryReason:'Direct model answers preserved. The exact geometry link could not be reopened.',
       coordinateFormat:'normalized XYXY within this selected image',...(row.forExtentClaim?{forExtentClaim:row.forExtentClaim}:{})});
     ids.push(row.boxDecisionId);evidenceIds['box_'+ids.length]=row.boxDecisionId;evidenceIds['visible_'+ids.length]=row.visibilityDecisionId;
     inputs.push({source,observedAt:frame.observedAt,sha256:frame.sha256,region:frame.region});
     const candidate=result.catalog?.candidates?.find(c=>c.questionId===row.boxId&&c.decisionEvidenceId===row.boxDecisionId);
     if(candidate?.source===source&&candidate.observedAt===frame.observedAt)catalog.push(candidate);
   }
 };
 // Two native questions per camera. Keep all requested sources reachable.
 for(let i=0;i<cameras.length;i+=8)await batch(cameras.slice(i,i+8));
 return {ids,catalog,problems,inputs,sessions,evidenceIds,rawViews};
}
function geometry(cfg,payload,signal){
 return new Promise((ok,bad)=>{
   const env=require('./sensory-tools.cjs').environment(cfg);
   const reader=payload.geometryId?resolve(dirname(cfg.script),'mask_position_read.py'):script(cfg);
   const child=spawn(cfg.python,['-B',reader],{windowsHide:true,env,signal,stdio:['pipe','pipe','ignore']});
   const chunks=[];
   child.stdout.on('data',part=>chunks.push(part));
   child.stdin.on('error',bad);child.on('error',bad);
   child.on('close',code=>{
     if(code!==0)return bad(Error('Geometry unavailable.'));
     try{const value=JSON.parse(Buffer.concat(chunks).toString('utf8'));
        if(value?.schema!==1||!Array.isArray(value.views))throw Error('Missing measurements.');
        ok(value);
     }catch(e){bad(e)}
   });
   child.stdin.end(JSON.stringify(payload));
 });
}
function identity(args,dbFile){
 const id=args.entityId;
 if(!id&&!args.name)return {};
 let db;
 try{
   db=new DatabaseSync(dbFile,{readOnly:true});db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=150');
   const rows=db.prepare("SELECT id,label FROM entity WHERE kind IN ('physical-entity','spatial-pin') AND "+
     (id?"id=?":"label=? COLLATE NOCASE")).all(id||args.name);
   if(!rows.length&&id)throw problem('That entityId is not a registered physical subject. Use a current ID or supply a name instead.');
   if(!rows.length)return {name:args.name};
   if(rows.length!==1)return {};
   const known=rows[0];
   if(id&&args.name){
     const canonicalName=x=>x.trim().replace(/\s+/gu,' ').toLowerCase();
     if(canonicalName(args.name)!==canonicalName(known.label))
       throw problem('That label does not match the registered entityId. Check the catalog, then give just the correct ID or its matching name.');
   }
   const existing=db.prepare("SELECT a.id FROM assertion a WHERE a.semantics='named-spatial-pin' AND a.entity_id=? AND "+
     "NOT EXISTS(SELECT 1 FROM relation r WHERE r.target_id=a.id AND r.kind='revises-spatial-pin')").all(known.id);
   return {entityId:known.id,label:known.label,prior:existing.map(x=>x.id)};
 }finally{db?.close()}
}
const regionId=view=>view.geometryType==='mask2d'?view.geometryId:view.boxDecisionId;
function tolerance(best,report){
 const ids=best.ids,samples=[];
 let angular=0,range=0,supports=0,angularCount=0;
 const distance=(a,b)=>Math.hypot(...a.map((x,i)=>x-b[i]));
 for(const v of report.views.filter(x=>ids.includes(regionId(x)))){
   const ray=v.ray;if(!ray)continue;
   const d=distance(ray.originXYZ,best.point);
   let far=d;
   for(const o of v.alternatives||[]){
     // A reverse crossing and an unsupported floor model are not depth votes.
     if(o.method==='floor-contact'&&v.recognition!=='standing')continue;
     if(o.method==='scan-surface'&&o.firstFace!=='front')continue;
     if(o.centerXYZ?.length===3){
       if(o.method!==best.method)range=Math.max(range,distance(best.point,o.centerXYZ));
       far=Math.max(far,distance(o.centerXYZ,ray.originXYZ));
       samples.push(o.method);
     }
     for(const interval of [o.rangeExtent,o.middleHalf]){
       if(!Array.isArray(interval))continue;
       for(const m of interval)if(Number.isFinite(m)&&m>=0){
         range=Math.max(range,Math.abs(d-m));far=Math.max(far,m);supports++;
       }
     }
   }
   if(Number.isFinite(ray.centerSensitivityPerUnit)){
     angular=Math.max(angular,far*ray.centerSensitivityPerUnit);angularCount++;
   }
 }
 let estimate=range+angular;
 let method='Spread of the available historical depth estimates plus center-ray alignment sensitivity. An estimate of disagreement, not a confidence interval.';
 if(best.method==='matched-centers'){
   const pair=report.comparisons.find(p=>p.decisionEvidenceIds.every(id=>ids.includes(id)));
   const outer=pair?.searchRegion;
   if(outer?.point&&Number.isFinite(outer.radius)){
     estimate=distance(best.point,outer.point)+outer.radius;
     method='Covers the conditional common-point search bounds around the matched estimate, assuming the same stationary point in both views.';
   }
 }else if(!supports&&new Set(samples).size<2){
   method='Only the angular sensitivity of the ray at this distance. No independent depth spread was available.';
 }
 const usable=Number.isFinite(estimate)&&estimate>0;
 const mapRadius=usable?estimate:null;
 const value={radius:mapRadius,unit:'map',basis:usable?method:'No numerical spread available. Supply an estimated radius if appropriate.',
   sampledMethods:distinct(samples),angularSensitivity:angularCount?angular:null,depthSpread:supports||new Set(samples).size>1?range:null};
 const scale=report.map?.metersPerMapUnit;
 if(usable&&Number.isFinite(scale)&&scale>0){
   value.meters=mapRadius*scale;value.feet=value.meters/0.3048;
   value.scaleStatus=report.map.scale?.status;
   const round=x=>Number(x.toPrecision(2));
   const metric=value.meters<1?round(value.meters*100)+' cm':round(value.meters)+' m';
   value.description='Estimated position radius about '+metric+' ('+round(value.feet)+' ft).';
 }
 return value;
}
function choose(report,binding,unassessedOnly=false){
 const candidates=[];
 const add=(tier,method,point,ids,why,quality,assumption)=>{
   if(!Array.isArray(point)||point.length!==3||!point.every(Number.isFinite))return;
   candidates.push({tier,method,point,ids,why,quality,assumption});
 };
 for(const pair of report.comparisons){
   if(pair.sameTargetText===false)continue;
   if(!unassessedOnly&&pair.status==='conditional-outer-bound'&&pair.point&&pair.parentUV?.length===2){
     const witnesses=pair.decisionEvidenceIds.map(id=>report.views.find(x=>x.boxDecisionId===id));
     if(witnesses.length!==2||!witnesses.every(v=>['standing','visible'].includes(v?.recognition)))continue;
     const reliability=Math.min(...witnesses.map(v=>v.modelPredictedIoU||0));
     add(6,'matched-centers',pair.point,pair.decisionEvidenceIds,'The calibrated center estimate projects inside both original target boxes.',reliability,pair.assumption);
   }
 }
 for(const view of report.views){
   if(view.geometryStatus!=='registered')continue;
   if(unassessedOnly?view.recognition!=='unassessed':!visible.has(view.recognition))continue;
   const partial=view.recognition==='partial';
   const quality=view.modelPredictedIoU||0;
   const areaId=regionId(view);
   if(!hex(areaId))continue;
   for(const m of view.alternatives||[]){
     const method=m.method;
     if(method==='floor-contact'&&view.recognition==='standing'&&m.axisOverhangPx===0)
       add(5,method,m.centerXYZ,[areaId],'The model reported a visible base on the floor and the calibrated upright projection fits inside its box.',quality,m.uncertainty);
     if(method==='scan-surface'&&view.surface?.status==='hit'&&m.firstFace==='front')
       add(partial?2:4,method,m.centerXYZ,[areaId],partial?'A visible fragment projects to this front-facing scan surface.':'The center ray hits this front-facing historical surface.',quality,m.uncertainty);
     if(method==='scan-landmarks'&&!partial&&m.sampleCount>0)
       add(3,method,m.centerXYZ,[areaId],view.geometryType==='mask2d'?'Historical features inside the exact mask provide a median depth estimate.':'Historical features inside the box provide a median depth estimate.',quality,m.uncertainty);
     if(method==='scan-observer'&&!partial&&m.tracks>0)
       add(2,method,m.centerXYZ,[areaId],'Features in a nearby historical scan view provide a range estimate.',quality,m.uncertainty);
     if(method==='scan-surface'&&m.firstFace==='unknown'&&!partial)
       add(1,method,m.centerXYZ,[areaId],'A scan intersection is available but its orientation is unknown.',quality,m.uncertainty);
   }
 }
 candidates.sort((a,b)=>b.tier-a.tier||b.quality-a.quality);
 if(!candidates.length)return;
 const top=candidates[0];
 const issues=[];
 const disagreements=report.comparisons.filter(p=>p.status==='disjoint-under-model'&&p.decisionEvidenceIds.some(id=>top.ids.includes(id)));
 const views=report.views.filter(v=>top.ids.includes(regionId(v)));
 if(unassessedOnly)issues.push('Conditional geometry only. No automatic recognition. Use this candidate only after establishing that the measurement actually depicts the object.');
 if(disagreements.length)issues.push('No shared point fits at least one other sighting, even allowing for alignment error. The proposed point uses only the listed input(s). Check for different objects, parts, or times.');
 if(report.comparisons.some(p=>p.sameTargetText===false))issues.push('The recorded questions name different targets. Treat estimates separately until correspondence is established.');
 if(views.some(v=>v.recognition==='partial'))issues.push('Only part of the object is visible. The point may be on that fragment or on a background surface.');
 const extent=require('./visible-matches.cjs').extentWarning;
 const warning=views.map(v=>extent(v.modelPredictedIoU)).find(Boolean);
 if(warning)issues.push(warning);
 const inputs=views.map(v=>({source:v.source,observedAt:v.observedAt,recognition:v.recognition,recognitionScore:v.probabilities?.[v.recognition],predictedBoxIoU:v.modelPredictedIoU}));
 const alternatives=candidates.filter(c=>c.ids.length===1&&!top.ids.includes(c.ids[0]));
 const independent=new Map();
 for(const c of alternatives){
   if(independent.has(c.ids[0]))continue;
   const gap=Math.hypot(...c.point.map((x,i)=>x-top.point[i]));
   independent.set(c.ids[0],{boxDecisionId:c.ids[0],method:c.method,centerXYZ:c.point,separationMap:gap,
     ...(report.map?.metersPerMapUnit?{approximateSeparationMeters:gap*report.map.metersPerMapUnit}:{})});
 }
 const bindingIds=views.length===1&&views[0].geometryType==='mask2d'
    ?{geometryId:views[0].geometryId}:{decisionEvidenceIds:top.ids};
 const args={...bindingIds,catalog:{method:top.method}};
 if(binding.entityId)args.entityId=binding.entityId;
 else if(binding.name)args.name=binding.name;
 const uncertainty=tolerance(top,report);
 const depthComparison=require('./range-disagreement.cjs').breakdown(top,report,uncertainty);
 const floor=report.structure?.floor;
 const coversFloor=Array.isArray(floor)&&floor.length>=3&&Number.isFinite(uncertainty.radius)
     ?floor.every(v=>v.length===3&&Math.hypot(...v.map((x,i)=>x-top.point[i]))<=uncertainty.radius):undefined;
 if(coversFloor)issues.push('The estimate radius covers the entire measured floor polygon. It does not narrow the location to a useful part of this floor.');
 if(uncertainty.radius!==null){
    args.radius=uncertainty.radius;args.radiusUnit='map';args.radiusBasis=uncertainty.basis;
 }
 const existing=binding.prior||[];
 const pin=existing.length?{alreadyPlaced:true,currentRevisionIds:existing,review:{tool:'query_spatial_pins',args:{operation:'resolve',name:binding.entityId}},
      note:'Check the current location. To change it, supply the intended prior revision in revises.',candidateArguments:args}:
      {tool:'pin_spatial_thing',args,...(!args.entityId&&!args.name?{add:'name or entityId'}:{})};
 return {centerXYZ:top.point,radius:uncertainty.radius,radiusUnit:'map',radiusDescription:uncertainty.description,uncertainty,depthComparison,method:top.method,...bindingIds,
    sources:top.ids.map(id=>report.views.find(x=>regionId(x)===id).source),
    basis:top.why,assumption:top.assumption,provisional:true,coversFloor,inputs,
    ...(issues.length?{issues}:{}),...(independent.size?{separateEstimates:[...independent.values()]}:{}),pin};
}
function present(report,source,binding,mode){
 const missing=(source.rawViews||[]).filter(row=>!report.views.some(v=>v.boxDecisionId===row.boxDecisionId));
 if(missing.length)report={...report,views:[...report.views,...missing]};
 const best=report.map&&choose(report,binding);
 const count=matchCount.describe(report.views);
 const detected=report.views.filter(x=>visible.has(x.recognition)||x.recognition==='multiple');
 const result={status:best?'estimated':detected.length?'observed-without-position':
     report.views.length?'not-established':'unavailable',input:mode,placementWritten:false,
   ...(best?{best}:{}),matchScope:'Per view. Do not sum across cameras. A prior single-target question does not establish a count.',visibleMatches:count.matches,map:report.map,observedIn:detected.map(x=>x.source),views:report.views,
   comparisons:report.comparisons,unavailable:[...source.problems,...report.unavailable],
   meaning:'Test whether the proposed point belongs to the described object. Each ray comes from the exact recorded box. Map measurements are historical. A search region is not a position. Receiver times do not establish synchronization.',
   sources:distinct(report.views.flatMap(x=>[x.source,...x.choiceInputs])),identityVerified:false};
 if(!best&&report.map&&report.views.some(v=>v.recognition==='unassessed')){
   const conditional=choose(report,binding,true);
   if(conditional){
     result.conditionalPosition=conditional;result.status='conditional-geometry';
     result.reason='The measurement can be used without repeating inference. Check the associated original answers before accepting this geometry. Recognition was not inferred from the box.';
   }
 }
 if(result.unavailable.length&&report.views.length)result.coverage='partial';
 if(!best&&!result.conditionalPosition)result.reason=detected.length?'No defensible point was selected. Retain the usable image or bearing and the specific limitation.':'No recognizable target established in the available views. This does not establish absence.';
 if(count.many){
   result.status='multiple-candidates';
   result.reason='Several matches in at least one view. Distinguish them by region or feature. A single forced box cannot identify all of them.';
   if(best){
     result.singleViewEstimate=best;
     delete result.best;
   }
 }else if(count.none){
   result.status='no-visible-match';
   result.reason='Zero recognizable matches reported in the views assessed. Limit a negative finding to the area and time actually visible.';
 }else if(best?.coversFloor){
   result.status='location-unresolved';
   result.broadEstimate=best;
   result.reason='The radius covers the measured floor. This estimate cannot single out a location. A mistaken match, several objects, a broad box or uncertain depth could explain it. The radius does not determine existence or count.';
   delete result.best;
 }
 return result;
}
// Compare two optional uncertainty regions in the same registered map.
// Neither radius is a physical footprint or calibrated confidence interval.
function compareRevision(prior,estimate,gap){
 const known=prior.locationUncertainty?.mapRadius;
 const proposed=estimate.radiusUnit==='map'?estimate.radius:undefined;
 const result={earlierObservationAt:prior.observedAt};
 const valid=x=>Number.isFinite(x)&&x>=0;
 if(!valid(gap)||!valid(known))return result;
 result.existingRadiusMap=known;
 result.proposalCenterInExistingRadius=gap<=known;
 if(!valid(proposed))return result;
 result.proposedRadiusMap=proposed;
 result.overlap=gap===0&&known===proposed?'same-region':
   gap+proposed<=known?'proposal-inside-earlier':
   gap+known<=proposed?'earlier-inside-proposal':
   gap>known+proposed?'separate':'intersecting';
 const old=prior.decisionEvidenceIds;
 if(Array.isArray(old)&&old.length&&estimate.decisionEvidenceIds?.length)
   result.sharedMeasurement=old.some(id=>estimate.decisionEvidenceIds.includes(id));
 if(gap<=known&&gap<=proposed)
   result.interpretation='Each center fits inside the other estimate. A new sighting can be recorded as a claim on the same subject without replacing its location. Agreement alone does not improve depth evidence.';
 else if(result.overlap==='separate')
   result.interpretation='The regions do not overlap. Identity, motion, timing and depth assumptions can all explain the discrepancy.';
 return result;
}
async function previous(z,cfg,binding,output,signal){
 const estimate=output.best||output.conditionalPosition||output.broadEstimate||output.singleViewEstimate;
 const pin=estimate?.pin;
 if(!pin?.alreadyPlaced||!binding.entityId)return;
 // The same public resolver supplies the active revision, compatibility,
 // scope and meaning. Never derive a new position from a search center.
 const result=await require('./spatial-pin-tool.cjs').queryPins(z,{operation:'resolve',name:binding.entityId},cfg,{signal});
 if(!Array.isArray(result.active)||!result.active.length)return;
 const before=new Set(pin.currentRevisionIds);
 if(result.active.length!==before.size||result.active.some(r=>!before.has(r.id))){
   pin.reviewStatus='changed-during-lookup';return;
 }
 pin.current=result.active.map(row=>{
   const value=require('./pin-answer.cjs').summarize(row);
   const {revisionId,status,meaning,positionKind}=value;
   const prior={revisionId,status,positionKind,meaning};
   const ok=value.mapCompatible&&value.mapTransformSha256===output.map?.mapTransformSha256;
   if(!ok||!value.centerXYZ)return {...prior,comparison:'different-map-or-missing-point'};
   if(positionKind==='projected-search-sphere'||row.value.geometry.scanContext?.firstFace==='back')
      return {...prior,comparison:'unresolved-depth',checkArea:value.checkArea};
   const gap=Math.hypot(...value.centerXYZ.map((x,i)=>x-estimate.centerXYZ[i]));
   const scale=output.map.metersPerMapUnit;
   return {...prior,centerXYZ:value.centerXYZ,separationMap:gap,uncertaintyComparison:compareRevision(value,estimate,gap),
     ...(scale?{approximateSeparationMeters:gap*scale,approximateSeparationFeet:gap*scale/0.3048}:{}),
     ...(Number.isFinite(estimate.radius)?{insideProposedRadius:gap<=estimate.radius}:{}),
     comparison:'Compare existing and proposed locations. Agreement is conditional on identity and shared calibration. It does not establish persistence or motion.'};
 });
 pin.reviewStatus='resolved';
}
async function query(z,input,cfg,{signal}={}){
 const args=z.object(definition(z).schema).strict().parse(input);
 const allowed=cfg.authorizedSources||[],cameras=distinct(args.cameras||allowed);
 if(!cameras.length||cameras.some(s=>!allowed.includes(s)))throw problem('Choose camera names currently returned by sense_capabilities.');
 const binding=identity(args,cfg.knowledgeDb);
 if(args.geometryId){
   if(args.decisionEvidenceIds)throw problem('Use geometryId for the source mask or decisionEvidenceIds for boxes. Do not combine separate measurements in one estimate.');
   let report;
   try{report=await geometry(cfg,{geometryId:args.geometryId,cameras},signal)}
   catch{signal?.throwIfAborted();return {status:'unavailable',input:'retained',sources:[],placementWritten:false,
       reason:'No registered source mask in this selection. Check geometryId and camera scope. No new exposure was requested.'}}
   const v=report.views[0];
   if(report.views.length!==1||v.geometryType!=='mask2d'||v.geometryId!==args.geometryId||
      !cameras.includes(v.source)||!report.sources?.every(s=>allowed.includes(s)))throw problem('Mask identity or source scope changed.');
   const proposed=choose(report,binding,true);
   const output={status:!proposed?'observed-without-position':proposed.coversFloor?'location-unresolved':'conditional-geometry',
      input:'retained',sources:report.sources,views:report.views,map:report.map,unavailable:report.unavailable,
      placementWritten:false,identityVerified:false,description:args.description,
      ...(proposed?.coversFloor?{broadEstimate:proposed}:proposed?{conditionalPosition:proposed}:{}),
      meaning:'The point uses an interior pixel of the recorded mask and its exact optical alignment. Detector labels are only proposals. Confirm the target independently before choosing a pin. No automatic floor contact assumption.'};
   try{await previous(z,cfg,binding,output,signal)}
   catch{signal?.throwIfAborted();if(proposed?.pin?.alreadyPlaced)proposed.pin.reviewStatus='lookup-unavailable'}
   return output;
 }
 const history=!!args.decisionEvidenceIds;
 const source=history?{ids:distinct(args.decisionEvidenceIds),problems:[],catalog:[],inputs:[],sessions:[]}:
     await acquire(args,cameras,plan=>require('./decision-tool.cjs').queryDecision(z,plan,cfg,{signal}),signal);
 let report={views:[],comparisons:[],unavailable:[],map:null};
 if(source.ids.length){
    try{report=await geometry(cfg,{ids:source.ids,cameras,catalog:source.catalog},signal)}
    catch(e){signal?.throwIfAborted();report.unavailable=source.ids.map(boxDecisionId=>({boxDecisionId,reason:'Position reader unavailable. Original measurements retained.'}))}
 }
 const output=present(report,source,binding,history?'retained':'fresh');
 if(!history){
   output.sources=distinct([...output.sources,...source.inputs.map(v=>v.source)]);
   output.evidenceIds=source.evidenceIds;output.persisted=!!source.ids.length;
   if(source.inputs.length)output.frame={views:source.inputs,observedAt:source.inputs.map(x=>x.observedAt).sort().at(-1)};
   output.senseRequestIds=source.sessions;
 }
 try{await previous(z,cfg,binding,output,signal)}
 catch(e){signal?.throwIfAborted();if(output.best?.pin?.alreadyPlaced)output.best.pin.reviewStatus='lookup-unavailable'}
 output.description=args.description;
 if(history)output.referenceScope='The description says what you are looking for. Check askedAbout on each original observation before associating a position with that object.';
 if(report.map?.scale?.status==='estimated')output.scaleNote='XYZ and tool arguments use native map units. Physical distances are approximate.';
 if(!report.map?.metersPerMapUnit)output.scale='No measured scale in this map. Use radiusUnit map, or state an independent estimate in ft or m. A physical distance cannot be silently converted to map units.';
 return output;
}
// One numerical read for all original locate answers. Never request another
// image or combine different targets into a triangulation.
const batchWitness=new WeakMap();
function comparisons(result,estimates){
 const pairs=[];
 for(const v of result?.views||[]){
   const p=result.best;
   if(p?.decisionEvidenceIds?.length===1&&p.decisionEvidenceIds[0]===v.boxDecisionId)
       pairs.push([require('./position-comparison.cjs').sample(v,p,result.map),p]);
 }
 if(estimates)for(const p of estimates.values()){
   const saved=batchWitness.get(p);
   if(saved)pairs.push([saved,p]);
 }
 return pairs;
}
async function individual(cfg,located,catalog,signal){
 const selected=(located?.results||[]).filter(r=>r.status==='judged'&&visible.has(r.appearance)&&
     hex(r.boxDecisionId)&&hex(r.visibilityDecisionId));
 const answers=new Map();
 if(!selected.length)return answers;
 const report=await geometry(cfg,{ids:selected.map(r=>r.boxDecisionId),cameras:cfg.authorizedSources,
     catalog:catalog?.candidates||[],individual:true},signal);
 if(!report.map)return answers;
 for(const row of selected){
   const v=report.views.find(x=>x.boxDecisionId===row.boxDecisionId&&x.visibilityDecisionId===row.visibilityDecisionId&&
      x.recognition===row.appearance&&x.askedAbout===row.subject);
   if(!v||!cfg.authorizedSources.includes(v.source)||v.choiceInputs.some(x=>!cfg.authorizedSources.includes(x)))continue;
   const estimate=choose({...report,comparisons:[],views:[v]},{});
   if(estimate){
     answers.set(row.boxDecisionId,{basis:estimate.basis,method:estimate.method,
        centerXYZ:estimate.centerXYZ,radius:estimate.radius,radiusUnit:'map',radiusDescription:estimate.radiusDescription,
        issues:estimate.issues,assumption:estimate.assumption,coversFloor:estimate.coversFloor,depthComparison:estimate.depthComparison,
        pin:estimate.pin,provisional:true});
     const position=answers.get(row.boxDecisionId);
     const sample=require('./position-comparison.cjs').sample(v,position,report.map);
     if(sample)batchWitness.set(position,sample);
   }else if(v.geometryReason||v.cameraCheck){
     answers.set(row.boxDecisionId,{cameraCheck:v.cameraCheck,reason:v.geometryReason||'No clear positioning method.'});
   }
 }
 require('./position-neighbors.cjs').attach(cfg,report.map,[...answers.values()]);
 return answers;
}
module.exports={compareRevision,geometry,comparisons,individual,available,definition,plan,acquire,choose,present,query};
