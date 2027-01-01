'use strict';
// Working views for the scheduled observer. Full authorized responses
// remain available through the ordinary scoped page reader.
const hash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
function reference(view){
 if(view?.kind!=='ask_decision'||view.status!=='ok'||!hash(view.senseRequestId)||
    !view.observations?.length||view.observations.some(v=>!hash(v.artifactId)||
        !['image','choice','box','noul','score'].includes(v.kind)))return;
 const observations=[];
 for(const v of view.observations){
   const {kind,source,observedAt,slot,label,artifactId,parentSize,bounds,decisionEvidenceId,answer}=v;
   if(kind==='image'){
     observations.push({kind,source,observedAt,slot,artifactId,parentSize,bounds});
     continue;
   }
   if(!hash(decisionEvidenceId)||answer?.type!==kind)return;
   const base={kind,source,observedAt,slot,label,artifactId,decisionEvidenceId};
   if(kind==='box'){
     if(v.geometryId!==v.artifactId||v.geometryType!=='box2d'||!bounds||!parentSize)return;
     observations.push({...base,parentSize,bounds,imageIndex:answer.imageIndex,confidence:answer.confidence,
          confidenceType:answer.confidenceType});
   }else if(kind==='choice'&&Number.isFinite(answer.probabilities?.[answer.value])){
     observations.push({...base,value:answer.value,probability:answer.probabilities[answer.value]});
   }else observations.push({...base,answer});
 }
 const {artifactIds,evidenceIds,...rest}=view;
 return {...rest,observations,detail:'brief',
   meaning:'One row per original measurement. For a box the artifactId is also its geometryId. Bounds are parent-image pixels, XYXY, right and bottom exclusive. A required box is not evidence of presence. Judgment labels do not assign an identity. Match the exact source, target and image. Use decisionEvidenceId for position checks. Full probabilities, normalized coordinates, citations and all original fields are in fullRead.'};
}
function changeEvidence(view){
 const samples=view.frame?.views;
 if(!view.persisted||!view.frame?.videoTimeline||!samples?.length||samples.some(v=>!v.source))return;
 const sources=[...new Set(samples.map(v=>v.source))];
 const times=samples.map(v=>Date.parse(v.observedAt));
 if(sources.length!==1||!times.every(Number.isFinite)||new Set(times).size<2)return;
 const eligible=Object.entries(view.answers??{}).flatMap(([key,answer])=>
   answer?.type==='temporal_grounding'&&hash(view.evidenceIds?.[key])?
     [{evidenceId:view.evidenceIds[key],source:sources[0]}]:[]);
 if(!eligible.length)return;
 return {observedChangeEvidence:eligible,
   observedChangeMeaning:'For observedChange, select one listed evidenceId and source, and describe the transition you have evidence for. A still artifact can support a claim but provides no interval. The clip supplies a window, not an exact transition time.'};
}
function video(view){
 if(view?.status!=='model_hypothesis'||!view.persisted||!view.frame?.videoTimeline||
     !view.frame.views?.length||!view.frame.videoCoverage||!view.evidenceIds||
     !hash(view.sensoryReceipt?.senseRequestId))return;
 const {views,...frame}=view.frame;
 const samples=views.map(({observedAt,source,frameIndex,region,annotated})=>({
   source,observedAt,frameIndex,region:region?.normalized,annotated}));
 if(samples.some(x=>!x.source||!x.observedAt))return;
 const {observations,artifactIds,evidenceIds,...receipt}=view.sensoryReceipt;
 if(!observations?.length)return;
 // Video and judgments keep their IDs, original coverage, timing and gaps.
 // Individual images remain accessible by the original request or fullRead.
 const selected=observations.filter(v=>v.kind!=='image');
 if(!selected.some(v=>v.kind==='video'))return;
 return {...view,frame:{...frame,samples},sensoryReceipt:{...receipt,observations:selected,
    readFrames:{tool:'sense_reference',args:{senseRequestId:receipt.senseRequestId}}},
    detail:'brief',coverageNote:'Recorded sample instants. Temporal localization estimates a segment even for absent events. Check occurrence separately. All frame witnesses and image artifact IDs are available through fullRead.'};
}
function subjectOverview(view,args){
 if(args.kind!=='entity'||view?.status!=='ok'||args.detail==='full'||!view?.entity||(!view.fullRead&&(!view.asof||!view.knownAt))||
    !Array.isArray(view.result)||!view.result.length||args.includeCorrected)return view;
 const {entity,result,links,linkCounts,linksHasMore,total,offset,hasMore,nextOffset,nextPage,
    status,kind,asof,knownAt,resolved,openQuestionCount,fullRead,inspectEarlierAreas}=view;
 const {placement,...identity}=entity;
 if(placement){
   const {assertionId,geometryType,positionKind,recordCount,observedAt,status,mapCompatible,currentPresence,
          coordinateFrame,units,mapTransformSha256,objectIdentityVerified}=placement;
   identity.placement={assertionId,geometryType,positionKind,recordCount,observedAt,status,mapCompatible,
      coordinateFrame,units,mapTransformSha256,objectIdentityVerified,currentPresence,
      ...(mapCompatible?{centerXYZ:placement.centerXYZ,radius:placement.locationUncertainty?.mapRadius??placement.radius,
         radiusKind:placement.radiusKind,uncertainty:placement.locationUncertainty?.description}:{})};
 }
 const rows=result.map(r=>{
   if(r.correction||r.semantics!=='named-spatial-pin')return r;
   const {id,label,entity_id,predicate,status,scope,semantics,mapCompatible,activePlacement,currentWorldPresence,
          valid_from,valid_to,recorded_at,revisionState}=r;
   const {geometry:g,decisionEvidenceIds,lastRegionObservedAt,mapTransformSha256,objectIdentityVerified}=r.value;
   return {id,label,entity_id,predicate,status,scope,semantics,mapCompatible,activePlacement,currentWorldPresence,
     valid_from,valid_to,recorded_at,revisionState,decisionEvidenceIds,lastRegionObservedAt,mapTransformSha256,objectIdentityVerified,
     geometryType:g.type,basis:r.placementSupport?.basis,evidenceIds:r.evidence?.map(x=>x.id),
     ...(mapCompatible&&identity.placement?.assertionId!==id?{centerXYZ:g.centerXYZ,radius:g.locationUncertainty?.mapRadius??g.radius,radiusKind:g.radiusKind}:{})};
 });
 const history=view.propertyHistory?.map(x=>{
   const {latestAssertionId,predicate,firstSampleAt,latestSampleAt,claimCount,distinctSampleTimes,evidenceSetCount}=x;
   return {latestAssertionId,predicate,firstSampleAt,latestSampleAt,claimCount,distinctSampleTimes,evidenceSetCount};
 });
 const related=view.related?.map(({entityId,name,entityType})=>({entityId,name,entityType}));
 const refs=view.judgmentSummary?.judgments;
 const working={status,kind,detail:'brief',resolved,asof,knownAt,entity:identity,result:rows,total,offset,hasMore,
    nextOffset,nextPage,links,linkCounts,linksHasMore,openQuestionCount,openQuestions:view.openQuestions,
    propertyHistory:history,related,inspectEarlierAreas,
    recordedObjectBearings:view.judgmentSummary?.recordedObjectBearings,
    fullRead:fullRead||{...args,entityId:identity.entityId,detail:'full',asof,knownAt},
    ...(refs?{citedJudgments:Object.keys(refs).length}:{}),
    note:'Recorded claims and position hypotheses. Names under related are lookup hints. The latest location is under entity.placement. Use fullRead for the complete record including optical witnesses, prior geometry, all cited judgments and cross-links. Read a specific measurement with get_knowledge kind decision and its evidenceId.'};
 return Buffer.byteLength(JSON.stringify(working))<Buffer.byteLength(JSON.stringify(view))?working:view;
}

function project(tool,args,view,pages,required){
 if(!pages?.keep||args.detail==='full')return;
 const compact=tool==='sense_reference'&&args.senseRequestId?reference(view):
    tool==='ask_decision'&&(args.video||args.references?.length)?video(view):undefined;
 if(!compact)return;
 const original=JSON.stringify(view);
 if(Buffer.byteLength(JSON.stringify(compact))+320>=Buffer.byteLength(original))return;
 return {...compact,fullRead:pages.keep(tool,original,required,pages.reopen?.(tool,args,view))};
}
module.exports={reference,video,project,subjectOverview,changeEvidence};
