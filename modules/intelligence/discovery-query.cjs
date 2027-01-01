'use strict';
// Compile a common intent to ordinary local questions on the same selection.
// No stored facts are fed to the judge. Keep both native answers, both IDs
// and the unchanged catalog. No placement is made here.
const matches=require('./visible-matches.cjs');
const invalid=(message,reason)=>Object.assign(Error(message),{code:'HOUSEBOT_DISCOVERY_INPUT',reason});
function expose(z,def){
 const locate=z.object({type:z.literal('locate'),id:z.string().min(1).max(80),
   subject:z.string().trim().min(1).max(400),imageIndex:z.number().int().min(0).optional().describe('Required for several selected images. Zero-based index of the actual target image, including in a grouped reference.')}).strict();
 def.schema.questions=z.array(z.union([def.schema.questions.element,locate])).min(1);
 def.description='To find things, send a whole camera source or selected stills with questions of type locate. Give each a distinct id and a plain subject. Each uses two judgments, one Choice about zero, one, several or unclear visible matches and one Box. For several matches describe distinct instances in separate questions. Use imageIndex for a target in a selection of several images. Inspect both together and use a fitting catalog option to place it. '+def.description.replace('Ask up to 16 independent questions of supplied evidence.', 'Ask independent questions of supplied evidence. For selected stills the tool splits larger requests into groups of 16 judgments on the same retained inputs. Each locate uses two slots. Other media accept up to 16 judgments.');
}
function compile(args){
 if(!args.questions.some(q=>q.type==='locate'))return;
 if(args.video||!(args.source||args.images?.length||args.references?.length||args.worldRegion))
    throw invalid('Use locate with a camera source, selected stills or original image references.','locate-needs-still');
 const reserved=new Set(args.questions.map(x=>x.id));
 if(reserved.size!==args.questions.length)throw invalid('Give each question a different id.','duplicate-question-id');
 const questions=[],pairs=[];
 let next=0;
 for(const q of args.questions){
   if(q.type!=='locate'){questions.push(q);continue}
   if(Math.max(args.images?.length||0,args.references?.length||0)>1&&q.imageIndex===undefined)
     throw invalid('Every locate needs its own imageIndex in a multi-image selection. Index the selected pictures from zero. Use one targeted question for each view where you want an item checked.','locate-missing-index');
   const target={subject:q.subject,...(q.imageIndex!==undefined?{imageIndex:q.imageIndex}:{})};
   let visibility;
   do{visibility='visibility_'+(++next)}while(reserved.has(visibility));
   reserved.add(visibility);
   questions.push({...target,id:visibility,type:'choice',attribute:'Recognition and visible support',
     instructions:'How many distinct objects matching the description can you recognize in the target view? Judge only the visible area. Check that the distinguishing features belong to the same object. If several match, report multiple.',
     criteria:{standing:'One recognizable upright match with the whole base visibly touching the floor.',
       visible:'One recognizable match with clear extent. Floor contact is absent, unclear or irrelevant.',
       partial:'One recognizable match with only part visible.',
       multiple:'Two or more distinct recognizable matches.',
       uncertain:'The view or the distinguishing features are too ambiguous to decide.',
       unseen:'Zero matches in the visible area. Apparent alternatives do not match.'}});
   questions.push({...target,id:q.id,type:'box',attribute:'Visible extent',
      instructions:'Enclose one matching object tightly in the target view. If there are several, box only the clearest individual. Exclude neighboring objects and surrounding background.'});
   pairs.push({subject:q.subject,boxId:q.id,visibility,counted:true,...(q.imageIndex!==undefined?{imageIndex:q.imageIndex}:{})});
 }
 if(questions.length>16)throw invalid('Each locate uses two questions. Split this selection into batches of at most 16 judgments. Reuse the same original artifact for the next batch when available.','native-judgment-capacity');
 return {args:{...args,questions},pairs};
}
function summarize(pairs,result,updateTool='propose_knowledge'){
 if(!pairs?.length||result?.status!=='model_hypothesis')return;
 const found=pairs.map(p=>{
   const choice=result.answers?.[p.visibility],box=result.answers?.[p.boxId];
   const ids=result.evidenceIds||{};
   if(choice?.type!=='choice'||box?.type!=='box'||!ids[p.boxId]||!ids[p.visibility])
     return {...p,status:'unresolved'};
   const linked=ids[p.visibility]!==ids[p.boxId]&&[ids[p.visibility],ids[p.boxId]].every(x=>/^[0-9a-f]{64}$/.test(x));
   const views=result.frame?.views?.length?result.frame.views:(result.frame?[result.frame]:[]);
   const index=p.imageIndex??box.imageIndex??(views.length===1?0:-1);
   const sameInput=!!views[index]?.source&&(box.imageIndex===undefined||box.imageIndex===index)&&
      (views.length===1||Number.isInteger(p.imageIndex));
   const joint=sameInput&&linked&&result.persisted?{forExtentClaim:{evidenceIds:[ids[p.visibility],ids[p.boxId]]}}:{};
   return {...p,status:'judged',appearance:choice.value,visibleMatches:matches.assessment(choice.value,p.counted?{multiple:true}:null),visibilityDecisionId:ids[p.visibility],...joint,
      boxDecisionId:ids[p.boxId],bounds:box.box,probabilities:choice.probabilities};
 });
 return {results:found,meaning:updateTool==='trigraph_update'?'The visibility judgment and rectangle are separate estimates. If a Trigraph property or relationship uses both recognition and extent, the compatibility field forExtentClaim contains both exact evidence IDs for trigraph_update. For a recognizable object, use its boxDecisionId with an existing named node and fitting catalog method only when location is relevant. No location was saved.':'The visibility judgment and required rectangle are separate estimates. When a claim uses both recognition and extent, forExtentClaim supplies both IDs for propose_knowledge. For a recognizable object, use its boxDecisionId with a matching catalog method and a name or existing entityId. No location was saved.'};
}

function canonicalLinks(path,values){
 const map=new Map();
 if(!path)return map;
 const db=new (require('node:sqlite').DatabaseSync)(path,{readOnly:true});
 try{
  db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=80');
  const refs=db.prepare("SELECT source_id native,id FROM evidence WHERE source_kind='decision_evidence' AND source_id IN (SELECT value FROM json_each(?))").all(JSON.stringify(values));
  for(const r of refs)map.set(r.native,map.has(r.native)?null:r.id);
  return map;
 }finally{db.close()}
}
function brief(view,enabled,knowledgeDb,questions=[],estimatesById=new Map()){
 const located=view.located;
 const receipt=view.sensoryReceipt||{};
 if(!located?.results?.length||!view.persisted||!view.frame)return;
 const rows=located.results;
 const count=Object.keys(view.answers||{}).length;
 if(count<2*rows.length||rows.some(r=>r.status!=='judged'))return;
 const pairedKeys=new Set(rows.flatMap(r=>[r.boxId,r.visibility]));
 const additional=[];
 for(const [key,answer]of Object.entries(view.answers)){
   if(pairedKeys.has(key))continue;
   const question=questions.find(q=>q.id===key);
   if(!question||!view.evidenceIds?.[key]||!answer||answer.type==='box')return;
   additional.push({question,answer,evidenceId:view.evidenceIds[key]});
 }
 const observations=Array.isArray(receipt.observations)?receipt.observations:[];
 const linked=canonicalLinks(knowledgeDb,Object.values(view.evidenceIds||{}));
 const artifact=(k,id)=>observations.find(o=>o.slot===k&&
    (o.evidenceIds?.includes(id)||(linked.get(id)&&o.evidenceIds?.includes(linked.get(id)))));
 const stills=view.frame.views?.length?view.frame.views:[view.frame];
 const images=stills.map(f=>({source:f.source,observedAt:f.observedAt,width:f.width,height:f.height,
   region:f.region?.normalized,sha256:f.sha256,timeBasis:f.timeBasis,
   objectBearing:require('./object-bearing.cjs').bearing(f)}));
 const originals=observations.filter(x=>x.kind==='image').map(x=>({source:x.source,observedAt:x.observedAt,
    artifactId:x.artifactId}));
 const estimates=new Map(),shown=new Set(additional.map(x=>x.evidenceId));
 const results=rows.map(row=>{
   const raw=view.answers[row.boxId];
   const c=view.catalog?.candidates?.find(x=>x.questionId===row.boxId&&x.decisionEvidenceId===row.boxDecisionId);
   const box=artifact(row.boxId,row.boxDecisionId),choice=artifact(row.visibility,row.visibilityDecisionId);
   const recognizable=['standing','visible','partial'].includes(row.appearance);
   const extentWarning=raw.confidenceType==='predicted_iou'?matches.extentWarning(raw.confidence):undefined;
   const item={...row,imageIndex:row.imageIndex??raw.imageIndex??0,
      boxQuality:{type:raw.confidenceType,score:raw.confidence},geometryId:box?.geometryId,
      visibilityArtifactId:choice?.artifactId,extentWarning};
   shown.add(row.boxDecisionId);shown.add(row.visibilityDecisionId);
   if(!recognizable)return {...item,meaning:matches.explain(row.appearance)};
   const proposal=estimatesById.get(row.boxDecisionId);
   if(proposal)item.position=proposal;
   if(!c)return {...item,placement:'No measured catalog options in this reply.'};
   const methods=(c.options||[]).map(o=>{
     if(!estimates.has(o.method))estimates.set(o.method,o.basis);
     return {method:o.method,centerXYZ:o.centerXYZ,uncertainty:o.uncertainty,
       firstFace:o.firstFace,rangeExtent:o.rangeExtent,middleHalf:o.middleHalf,
       sampleCount:o.sampleCount,tracks:o.tracks,landmarkSupport:o.landmarkSupport,
       axisOverhangPx:o.axisOverhangPx,baseHeightIfUpright:o.baseHeightIfUpright};
   });
   return {...item,exactNameMatch:c.exactNameMatch,relatedNames:c.relatedNames,
      placement:{units:c.units,mapTransformSha256:c.mapTransformSha256,methods,
       ...(methods.length?{}:{reason:c.reason,unavailable:c.unavailable})}};
 });
 if(shown.size!==count||Object.values(view.evidenceIds||{}).some(id=>!shown.has(id)))return;
 const options={};
 if(enabled.includes('pin_spatial_thing')&&estimates.size)options.place='Use pin_spatial_thing with name or entityId, decisionEvidenceIds containing the boxDecisionId and catalog.method matching the visible evidence. Centers are conditional alternatives. A previous placement requires an explicit revision.';
 if(enabled.includes('trigraph_update'))options.remember='Use trigraph_update to persist useful supported node properties or relationships using an exact existing node ID, stable predicate and evidenceIds. The compatibility field forExtentClaim.evidenceIds contains both exact judgment IDs when both recognition and extent support the update. A compulsory box cannot prove presence. Recognition-only updates use the relevant visibility ID. Location is optional and uses the separate existing pin_spatial_thing tool when credible.';
 else if(enabled.includes('propose_knowledge'))options.remember='Use propose_knowledge for distinct things even without depth. Reuse existing IDs or supply an ordinary name and entityType physical. Use relationTarget for a known neighbor when supported. If your finding uses the choice and mentions the box or its predicted overlap, use both forExtentClaim.evidenceIds even for a weak or negative result. A compulsory box cannot prove presence. Use just the relevant judgment for a recognition-only claim. A position still takes only the Box ID. To save it alongside a claim, use placement with the chosen pin arguments except name and entityId when available.';
 const nested=matches.containments(results);
 const overlapping=matches.overlaps(results,images);
 const supported=results.filter(r=>r.position?.provisional&&r.position.coversFloor!==true);
 const qualityTypes=new Set(supported.map(r=>r.boxQuality.type));
 if(qualityTypes.size===1)supported.sort((a,b)=>(b.boxQuality.score??0)-(a.boxQuality.score??0));
 const byExtent=supported.map(r=>({boxId:r.boxId,appearance:r.appearance,
    boxQuality:r.boxQuality,...(r.boxQuality.type==='predicted_iou'?{predictedBoxIoU:r.boxQuality.score}:{}),positionRadius:r.position.radiusDescription||r.position.radius}));
 return {status:view.status,persisted:view.persisted,detail:'locate',model:view.model,
   ...(byExtent.length?{positionOptions:byExtent,positionMeaning:'Targets with candidate positions; scores retain their native provider confidence type and are ordered only when the type matches. Check the matching result and assumptions. Confirm the subject before using position.pin. Full-floor uncertainty is flagged in the individual results.'}:{}),
   ...(additional.length?{additionalJudgments:additional}:{}),
   ...(nested.length?{nestedPredictions:nested}:{}),
   ...(overlapping.length?{overlappingPredictions:overlapping,
     overlapMeaning:'Strongest overlap for each predicted rectangle on the exact same image. Coverage is the fraction of the named rectangle shared with the other. Overlap cannot distinguish two objects from two descriptions of one object. Use the original image and compare the exact boxes before counting or placing them.'}:{}),
   senseRequestId:receipt.senseRequestId,images,originals,results,
   ...(enabled.includes('sense_segment')&&receipt.instanceOptions?{instanceOptions:receipt.instanceOptions}:{}),
   ...(results.some(row=>row.placement?.methods?.some(option=>option.landmarkSupport))?
     {depthSupport:'Landmark ranges use map units along the ray. middleHalfOuter brackets the central half of the historical samples. fullRange includes the extremes. Neither is a confidence interval for the object. A large gap can reflect several surfaces.'}:{}),
   registration:'Use images[imageIndex].objectBearing for this exact exposure. A different status snapshot need not share its frame. A registered bearing indicates direction only. Consult the measured position or depth alternatives on the matching row.',
   coordinates:'Box bounds are normalized within the selected image. Box quality estimates overlap, not presence. Rectangles are returned even for unseen targets. Related names and earlier box overlaps are lookup hints.',
   ...(estimates.size?{methods:Object.fromEntries(estimates)}:{}),
   ...options,knowledgeIndex:view.knowledgeIndex,placementWritten:false,
   expand:'Use get_knowledge with fullRead for the original answers, all geometry options and their exact arguments, image witnesses and complete measurement details in this client.'};
}
// Only the visibility side of a locator pair can make a target eligible.
// An overlapping rectangle, a negative judgment or a second camera cannot.
// This selects a possible skill. It never creates or validates a world edge.
function jointView(located,result){
  if(!located?.results||result?.status!=='model_hypothesis'||!result.persisted||!result.frame)return;
  const views=result.frame.views?.length?result.frame.views:[result.frame];
  const buckets=new Map();
  for(const row of located.results){
    if(row.status!=='judged'||!['visible','standing','partial'].includes(row.appearance))continue;
    const index=row.imageIndex??result.answers?.[row.boxId]?.imageIndex??(views.length===1?0:undefined);
    const view=views[index];
    if(!view?.source||!view.observedAt||!view.sha256||view.annotated)continue;
    if(result.evidenceIds?.[row.visibility]!==row.visibilityDecisionId||
       result.evidenceIds?.[row.boxId]!==row.boxDecisionId||
       result.answers?.[row.visibility]?.value!==row.appearance||
       result.answers?.[row.boxId]?.type!=='box')continue;
    const key=JSON.stringify([index,view.source,view.observedAt,view.sha256]);
    if(!buckets.has(key))buckets.set(key,new Map());
    buckets.get(key).set(row.subject.trim().toLowerCase(),{imageIndex:index,boxId:row.boxId,visibility:row.visibility});
  }
  const groups=[...buckets.values()].filter(g=>g.size>1).map(g=>[...g.values()]);
  if(groups.length)return groups;
}
module.exports={compile,expose,summarize,brief,jointView};
