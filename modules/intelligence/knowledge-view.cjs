/* Scheduled Housebot working view. Original records remain on the same read
 * path with detail=full. Only an explicit brief scene request returns excerpts.
 */
function timeFields(t){
 if(!t)return {};
 const v={observedAt:t.lastObservationAt};
 if(t.expectation)v.expectation=t.expectation;
 if(t.observedChange)v.observedChange=t.observedChange;
 if(t.expectedExpiryAt)v.expectedExpiryAt=t.expectedExpiryAt;
 if(t.observedEndAt)v.observedEndAt=t.observedEndAt;
 if(t.endEvidence)v.endEvidence=t.endEvidence;
 if(t.reportedEndAt){v.reportedEndAt=t.reportedEndAt;v.endEvidenceStatus=t.endEvidenceStatus;}
 if(t.state&&t.state!=='unestimated')v.timeState=t.state;
 return v;
}
function fact(f){
 if(!f)return null;
 const {predicate,summary,assertionId,evidenceIds,sourceKinds,sources,scope,direction,
        neighborId,neighborName,relationCoverage,propertyCoverage}=f;
 return {predicate,summary,...timeFields(f.time),
         ...(sources?.length?{sources}:sourceKinds?.length?{sourceKinds}:{}),
         assertionId,evidenceIds,scope:scope==='general'?undefined:scope,
         direction,neighborId,neighborName,relationCoverage,propertyCoverage};
}
function inventory(r){
 const {entityId,entityType,name,hasSpatialPlacement,linkCounts}=r;
 const placement=r.placement;
 return {entityId,name,entityType,hasSpatialPlacement,registration:r.registration,
    ...(placement&&placement.category!=='missing'?{placement}:{}),
    ...(linkCounts?.incoming||linkCounts?.outgoing?{linkCounts}:{}),
    ...(!r.latestFact?{latestRecordedAt:r.latestRecordedAt}:{}),latestFact:fact(r.latestFact)};
}
function claim(r){
 if(!r?.id||!r.time||r.correction||
    !['model-consolidation-hypothesis','entity-relation-hypothesis'].includes(r.semantics))return r;
 const {id,label,entity_id,predicate,scope,value,evidence,status}=r;
 // Preserve the writer's original value, including any uncertainty.
 const related=r.semantics==='entity-relation-hypothesis';
 const notes=r.observation||(related?value:{});
 return {id,label,entity_id,predicate,scope,status,...timeFields(r.time),
    ...(r.sharedSound?{sharedSound:r.sharedSound}:{}),reviewRecordings:r.reviewRecordings,audioAnalysis:r.audioAnalysis,
    priorExpectation:r.priorExpectation,forecastReviewStatus:r.forecastReviewStatus,
    openQuestion:notes.openQuestion,resolvesQuestionId:notes.resolvesQuestionId,
    artifactLinks:r.artifactLinks||notes.artifactLinks,
    value:related?{subjectEntity:value.subjectEntity,subjectLabel:value.subjectLabel,
             predicate:value.predicate,targetEntity:value.targetEntity,targetLabel:value.targetLabel,
             observedRange:value.observedRange,observedEndAt:r.time.observedEndAt,
             forecast:value.forecast,artifactLinks:value.artifactLinks,detail:value.detail}:value,
    evidence:evidence?.map(e=>({id:e.id,source_kind:e.source_kind,observed_at:e.observed_at,
        sampleSources:e.sampleSources,laterContext:e.laterContext,acousticWindow:e.acousticWindow,analysisWindow:e.analysisWindow,derivedInput:e.derivedInput,graphInputs:e.graphInputs,
        ...(e.sampleBounds?.firstAt!==e.sampleBounds?.lastAt?{sampleBounds:e.sampleBounds}:{})}))};
}
function hit(row){
 const a=row.assertion;
 if(!a)return row;
 const {content,assertion,...index}=row;
 const view=claim(a);
 if(view!==a)return {...index,assertion:view};
 // Preserve the indexed text when no equivalent structured body is shown.
 return row;
}
function scenePreview(row){
 const {evidenceId,source,observedAt,modality,description,citedBy,citationsHaveMore}=row;
 const chars=Array.from(description||'');
 const text=typeof row.searchExcerpt==='string'?
   {descriptionExcerpt:row.searchExcerpt,excerpt:true,excerptScope:Number.isInteger(row.searchSegmentIndex)?'matching segment':'matching passage',
    searchSegmentIndex:row.searchSegmentIndex,matchedSegmentsComplete:row.matchedSegmentsComplete,matchedFocus:row.matchedFocus}:
   typeof row.matchedSegmentExcerpt==='string'?
   {descriptionExcerpt:row.matchedSegmentExcerpt,excerpt:true,excerptScope:'matched segments',
    matchedSegmentsComplete:row.matchedSegmentsComplete,matchedFocus:row.matchedFocus}:
   row.segmentScopeStatus==='unavailable'?{excerptScope:'segment match unavailable'}:
   chars.length>360?
   {descriptionExcerpt:chars.slice(0,240).join('')+' […] '+chars.slice(-100).join(''),excerpt:true}:
   {description};
 const samples=row.samples||[],bySource=new Map();
 const matches=new Set(row.matchedSampleIndices??samples.map((_,i)=>i));
 for(const [i,s] of samples.entries()){
   const r=bySource.get(s.source)||{source:s.source,firstAt:s.firstAt,lastAt:s.lastAt,samples:0,matched:0};
   r.samples++;
   if(matches.has(i))r.matched++;
   if(Date.parse(s.firstAt)<Date.parse(r.firstAt))r.firstAt=s.firstAt;
   if(Date.parse(s.lastAt)>Date.parse(r.lastAt))r.lastAt=s.lastAt;
   bySource.set(s.source,r);
 }
 return {evidenceId,source,observedAt,modality,inputBasis:row.inputBasis,
   cameraInputFrameCounts:row.cameraInputFrameCounts,audioInputSource:row.audioInputSource,
   ...text,inputs:[...bySource.values()],
   ...(row.audioCoverage?{audioCoverage:row.audioCoverage}:{}),
   descriptionComplete:row.descriptionComplete,unfinishedSegmentIndices:row.unfinishedSegmentIndices,
   sourceGrouping:row.sourceGrouping,matchedSegmentIndices:row.matchedSegmentIndices,
   segmentInputs:row.segmentInputs,segmentScopeStatus:row.segmentScopeStatus,
   citedBy:citedBy?.map(({name,predicate,entityId})=>({name,predicate,entityId})),citationsHaveMore};
}
function outline(item){
 const {properties=[],links=[],...rest}=item;
 const [latest,...older]=properties;
 return {...rest,
    ...(latest?{latestProperty:latest}:{}),
    ...(older.length?{otherProperties:older.map(f=>f.predicate)}:{}),
    ...(links.length?{links:links.map(({direction,predicate,neighbor})=>({direction,predicate,neighbor}))}:{})};
}
function stalled(item){
 const {entityId,name,predicate,relationTarget,questionId,question,nextEvidence,openSince,questionCount,citedMethods}=item;
 return {entityId,name,predicate,relationTarget,questionId,question,nextEvidence,openSince,questionCount,
   importance:item.importance,importanceRated:item.importanceRated,
   citedMethods:citedMethods?.map(({source,mode,questionType,receiptCount,sampledAfterOpening,lastSampleAt})=>({
     source,mode,questionType,receiptCount,sampledAfterOpening,lastSampleAt
   }))};
}
function directory(response,args){
 const index=args.kind==='index', {boxComparison,nextPage,...rest}=response;
 const projected={...rest,result:response.result.map(index?outline:stalled),detail:'brief',
   nextPage:nextPage?{...nextPage,detail:'brief'}:null,
   fullRead:{...args,detail:'full',asof:response.asof,knownAt:response.knownAt},
   note:index?
      'Most recent property by sample time. Other property names and link labels are leads only. An incoming link starts at the neighbor. Use fullRead for summaries, IDs and link times, or entity with entityId for history.':
      'One unresolved question per topic. Receipt counts include earlier context. Use fullRead for every question ID, evidence, timing and any comparison leads. Revisit when the needed evidence becomes available.'};
 return Buffer.byteLength(JSON.stringify(projected),'utf8')<Buffer.byteLength(JSON.stringify(response),'utf8')?projected:response;
}
function projectKnowledge(response,args){
 if(!response||response.status!=='ok'||!Array.isArray(response.result))return response;
 if(args.kind==='index'||args.kind==='questions')return directory(response,args);
 if(args.kind==='scenes'&&args.detail==='brief'){
   const {result,nextPage,...rest}=response;
   return {...rest,detail:'brief',result:result.map(scenePreview),
     nextPage:nextPage?{...nextPage,detail:'brief'}:null,
     fullRead:{...args,detail:'full',asof:response.asof,knownAt:response.knownAt},
     note:'Page order uses description time. The next page continues with older matching descriptions. Samples may have gaps. Read the complete evidence before interpreting an excerpt. For one description use kind scenes with its evidenceId and detail full.'};
 }
 const transform=({entity:claim,entities:inventory,search:hit})[args.kind];
 if(!transform)return response;
 const projected={...response,result:response.result.map(transform)};
 if(args.kind==='entity'&&Array.isArray(response.links))projected.links=response.links.map(fact);
 projected.detail='brief';
 projected.fullRead={...args,detail:'full'};
 if(response.asof)projected.fullRead.asof=response.asof;
 if(response.knownAt&&args.kind!=='search'&&!(args.kind==='entities'&&response.result.some(r=>!r.latestRecordedAt&&!r.registration))){
   projected.fullRead.knownAt=response.knownAt;
 }
 if(args.kind==='entities'&&response.result.some(r=>!r.latestRecordedAt&&!r.registration)&&!args.asof){
   delete projected.fullRead.asof;
 }
 projected.interpretation='Stored hypotheses. Omitted forecasts are unestimated. For full timestamps, scope, provenance and evidence use fullRead. Reading a record does not refresh it.';
 // Keep small or empty answers in their original shape.
 return Buffer.byteLength(JSON.stringify(projected),'utf8')<Buffer.byteLength(JSON.stringify(response),'utf8')?projected:response;
}
module.exports={projectKnowledge};
