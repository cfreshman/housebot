'use strict';
// Only fields from the delivered answer. Never summarize raw media or
// model reasoning. The original page, including every field, stays intact.
const clip=(v,n=130)=>typeof v==='string'&&v.length>n?Array.from(v).slice(0,n-1).join('')+'…':v;
function frameSummary(v){
 return {source:v.source,recognition:v.recognition,score:v.probabilities?.[v.recognition],
    boxDecisionId:v.boxDecisionId,geometry:v.geometryStatus,
    issue:v.cameraCheck?.issue||v.cameraCheck?.alignment||v.geometryReason};
}
function core(tool,value){
 const {status}=value;
 if(tool==='get_housebot_prompt'&&value.version){
   const same=require('./scheduled-housebot.cjs').version()===value.version;
   return {status,version:value.version,installedInThisWake:same,
     check:{tool:'get_housebot_prompt',args:{knownVersion:value.version}},
     basis:same?'The complete definition was also supplied in this wake’s role. This version check returns the text only if it changes.':'A version check can find later updates to the definition.'};
 }
 if(tool==='sense_capabilities'&&Array.isArray(value.sources)){
   const report=value.serviceReport;
   return {at:value.asOf,registeredSources:value.sources.map(x=>x.name),
      cameraFramesWithCropAccess:value.sources.filter(x=>x.rawFrame?.availableForCrop===true).map(x=>x.name),
      sampledAt:report?.reportedAt,decisions:report?.decision,description:report?.descriptionService,
      basis:'Availability at query time. It does not establish coverage or the presence of a person.'};
 }
 if(tool==='get_knowledge'&&value.kind==='position-estimates'&&value.result?.length){
   return {status,kind:value.kind,pending:value.result.length,more:value.hasMore,
      checks:value.result.map(x=>({subject:clip(x.subject||x.entity,67),observedAt:x.observedAt,
         method:x.method,possibleExisting:x.checkIdentity?.map(i=>i.name)})),
      note:'These are your checks without matching saved evidence. Another measurement may already have placed the same thing.'};
 }
 if(tool==='get_knowledge'&&value.unfinishedPositions?.result?.length){
   const open=value.unfinishedPositions;
   return {status,kind:value.kind,unfinishedPositions:open.result.map(x=>({
      subject:clip(x.entity||x.subject||x.subjects?.[0],62),method:x.method,observedAt:x.observedAt})),
      savedByThisRead:false,reopen:open.all,
      note:'Review assumptions and uncertainty before saving. Estimates may overlap.'};
 }
 if(tool==='sense_reference'&&value.kind==='ask_decision'&&value.senseRequestId){
   return {status,senseRequestId:value.senseRequestId,sources:value.sources,
     judgments:(value.observations||[]).filter(x=>x.answer).length,observedAt:value.observedAt,
     subjects:[...new Set((value.observations||[]).map(x=>x.label).filter(Boolean))].map(x=>clip(x,66)),
     note:'Stored observations. No new sample or placement.'};
 }
 if(tool==='best_position_object'){
    const estimate=value.best||value.conditionalPosition;
    const out={status,placementWritten:value.placementWritten,input:value.input,description:clip(value.description,72)};
    if(!estimate)return {...out,reason:clip(value.reason,100),views:value.views?.map(frameSummary)};
    if(value.status==='estimated'&&estimate.pin?.args&&estimate.provisional&&!estimate.coversFloor){
      const views=value.views?.filter(v=>estimate.decisionEvidenceIds?.includes(v.boxDecisionId));
      return {...out,provisional:true,assumption:estimate.assumption,issues:estimate.issues,centerXYZ:estimate.centerXYZ,
        views:views?.map(v=>({source:v.source,askedAbout:clip(v.askedAbout,96),observedAt:v.observedAt,recognition:v.recognition})),
        radius:estimate.radiusDescription||estimate.radius,ifAccepted:estimate.pin};
    }
    return {...out,provisional:true,recognitionRequiresReview:!!value.conditionalPosition,
       method:estimate.method,centerXYZ:estimate.centerXYZ,radius:estimate.radiusDescription||estimate.radius,
       sources:estimate.sources,issues:estimate.issues,assumption:clip(estimate.assumption,130),
       existing:estimate.pin?.alreadyPlaced||false,existingRevision:estimate.pin?.currentRevisionIds,
       priorInsideProposedRadius:estimate.pin?.current?.[0]?.insideProposedRadius,
       nativeBoxIds:estimate.decisionEvidenceIds};
 }
 if(tool==='propose_knowledge'){
    const i=value.investigation;
    return {status,committed:value.commitCheck?.status,assertionId:value.assertionId,
      duplicate:value.duplicate,recordStatus:i?.recordStatus,question:clip(i?.question,96),
      locationOpen:i?.locationOpen,next:clip(i?.next,160),
      otherOpportunities:i?.otherOpportunities?.choices?.map(x=>[x.importance,clip(x.name,58)])};
 }
 if(tool==='pin_spatial_thing'){
    return {status,committed:value.commitCheck?.status,revisionId:value.revisionId,entityId:value.entityId,
      approximateCenterXYZ:value.approximateCenterXYZ,radiusKind:value.radiusKind,
      radius:value.locationUncertainty?.description||value.radius};
 }
 if(tool==='query_spatial_pins'&&value.active?.length){
   return {status,name:value.name,active:value.active.map(v=>({
      revisionId:v.revisionId||v.id,positionKind:v.positionKind||v.value?.geometry?.type,
      mapCompatible:v.mapCompatible,meaning:v.meaning,center:v.mapCompatible?v.centerXYZ||v.value?.geometry?.centerXYZ:undefined}))};
 }
 if(tool==='ask_decision'&&value.positionOptions?.length){
    return {status,placementWritten:false,positionOptions:value.positionOptions.slice(0,3),
       basis:'Historical estimates. Verify the target and the method before accepting one. Other judgments remain on the page.'};
 }
 if(tool==='ask_decision'||tool==='get_knowledge'){
   if(tool==='get_knowledge'&&value.kind==='inventory'&&Array.isArray(value.result)){
     const gaps=value.result.filter(r=>['unplaced','search-area','reverse-surface','name-only'].includes(r.placement));
     return {status,kind:value.kind,total:value.total,rows:value.result.length,hasMore:value.hasMore,
      unplacedInThisPage:gaps.length,unplaced:gaps.map(v=>clip(v.name,88)),unratedInThisPage:value.result.filter(x=>x.importanceRated===false||x.importance===undefined).length,
      basis:'Status at read time. Importance is a separate revisable judgment.'};
   }
   if(value.investigation){
     const it=value.investigation;
     return {status,recordStatus:it.recordStatus,question:it.question,locationOpen:it.locationOpen,
       next:it.next,revisitWhen:clip(it.revisit?.nextEvidence,140),assertionId:it.assertionId};
   }
   const observations=value.observations;
   const answers=Array.isArray(observations)?observations.map(v=>({id:v.id,subject:clip(v.question?.subject,65),answer:v.answer})):
     value.answers?Object.entries(value.answers).map(([k,answer])=>({id:value.evidenceIds?.[k],question:k,answer})):null;
   if(answers?.length){
      return {status,measurementCount:answers.length,sample:answers.slice(0,3).map(({id,subject,question,answer:a})=>({
          id,subject,question,type:a?.type,value:a?.value??a?.probability??a?.box,score:a?.probabilities?.[a?.value]??a?.confidence})),
          basis:'Box is an extent prediction, not presence. Scores describe the model output.'};
   }
   if(value.kind&&Array.isArray(value.result))return {status,kind:value.kind,rows:value.result.length,hasMore:value.hasMore,
     focus:value.recentOutcomes?.items?.slice(0,1).map(x=>({name:x.name,verdict:x.verdict,revisitWhen:clip(x.revisitWhen,150)}))};
 }
}
function summary(tool,value,capacity){
 if(capacity<50||value.delivery==='paged')return;
 let brief;
 try{brief=core(tool,value)}catch{return}
 if(!brief)return;
 const fits=x=>Buffer.byteLength(JSON.stringify(x))<=capacity;
 if(tool==='ask_decision'&&value.positionOptions?.length&&Array.isArray(value.results)){
   // Keep the target, original measurement, uncertainty and next action
   // together. Never turn a forced box or broad area into a saved pin.
   for(const option of value.positionOptions){
     const v=value.results.find(x=>x.boxId===option.boxId);
     const p=v?.position,frame=value.images?.[v?.imageIndex];
     if(!p?.provisional||p.coversFloor||!frame||p.pin?.tool!=='pin_spatial_thing'||
         !['visible','standing','partial'].includes(v.appearance)||
         p.pin.args?.decisionEvidenceIds?.length!==1||p.pin.args.decisionEvidenceIds[0]!==v.boxDecisionId||
         p.pin.args.catalog?.method!==p.method||v.exactNameMatch?.hasPlacement||
         v.relatedNames?.some(n=>n.hasPlacement))continue;
     const keep={status:value.status,placementWritten:false,available:value.positionOptions.length,
        option:{subject:v.subject,source:frame.source,observedAt:frame.observedAt,recognition:v.appearance,
           centerXYZ:p.centerXYZ,radius:p.radiusDescription??p.radius,assumption:p.assumption,issues:p.issues,
           possibleNames:v.relatedNames,ifAccepted:p.pin},
        basis:'One provisional estimate. Check the identity. Other results remain on the page.'};
     if(fits(keep))return keep;
   }
 }
 if(fits(brief))return brief;
 if(brief.unfinishedPositions){
   const {status,kind,unfinishedPositions,reopen,note}=brief;
   const outline={status,kind,unfinishedPositions:unfinishedPositions.length,reopen,note};
   if(fits(outline))return outline;
 }
 if(brief.ifAccepted){
   const {status,description,provisional,radius,assumption,issues,ifAccepted}=brief;
   const out={status,description,provisional,radius,assumption,issues,ifAccepted};
   if(fits(out))return out;
 }
 // Never truncate a list of safety conditions or a receipt ID.
 if(brief.sample){brief.sample=brief.sample.slice(0,1);if(fits(brief))return brief}
 const {status,recordStatus,committed,assertionId,placementWritten,provisional,
   recognitionRequiresReview,method,radius,existing,locationOpen,issues,next}=brief;
 const short={status,recordStatus,committed,assertionId,placementWritten,provisional,
   recognitionRequiresReview,method,radius,existing,locationOpen,issues,next};
 if(Object.keys(short).some(k=>k!=='status'&&short[k]!==undefined)&&fits(short))return short;
}
module.exports={summary};
