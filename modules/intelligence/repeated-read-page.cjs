'use strict';
// Compare freshly authorized answers inside one scheduled client. Only
// retain hashes. The page reader holds the *new* exact response and checks
// source grants again. A current lookup never replays an old response.
const {createHash}=require('node:crypto');
const hash=s=>createHash('sha256').update(s).digest('hex');
const bytes=s=>Buffer.byteLength(s);
function fingerprint(view){
 if(view.kind!=='entity')return hash(JSON.stringify(view));
 // Exclude only the lookup clock, the timestamped navigation link bound
 // to that clock, and elapsed ages recomputed from stored sample instants.
 // Do not strip arbitrary timestamp-like fields from a user's claim.
 const {asof,knownAt,result,links,judgmentSummary,fullRead,...rest}=view;
 if(fullRead?.asof===asof&&fullRead?.knownAt===knownAt&&asof&&knownAt){
    const {asof:asked,knownAt:cutoff,...query}=fullRead;
    rest.fullRead=query;
 }else if(fullRead)rest.fullRead=fullRead;
 const omitAge=row=>{
   if(Array.isArray(row?.artifactLinks))row={...row,artifactLinks:row.artifactLinks.map(link=>{
     const area=link?.areaHistory,args=area?.args;
     if(area?.tool!=='sense_history'||args?.kind!=='patch-history'||!asof||!knownAt||
        args.knownAt!==knownAt||args.timeRange?.endAt!==(Date.parse(asof)<Date.parse(knownAt)?asof:knownAt))return link;
     // Navigation window to the time of this lookup, never actual evidence.
     const {knownAt:clock,timeRange,...query}=args;
     const {endAt:through,...range}=timeRange;
     return {...link,areaHistory:{...area,args:{...query,timeRange:range}}};
   })};
   if(!row?.time?.lastObservationAt||!Number.isFinite(row.time.sampleAgeSeconds))return row;
   const {sampleAgeSeconds,...time}=row.time;
   return {...row,time};
 };
 let judgments=judgmentSummary;
 const boxes=judgments?.boxTargets,link=boxes?.inspect;
 if(link?.args?.asof===asof&&link?.args?.knownAt===knownAt&&asof&&knownAt){
    const {asof:asOfArg,knownAt:knownArg,...args}=link.args;
    judgments={...judgments,boxTargets:{...boxes,inspect:{...link,args}}};
 }
 return hash(JSON.stringify({...rest,result:result.map(omitAge),links:links?.map(omitAge),judgmentSummary:judgments}));
}
function overview(view){
 const {status,kind,entity,result,total,offset,hasMore,nextOffset,nextPage,asof,knownAt,
      openQuestionCount,linkCounts,linksHasMore}=view;
 const {name,entityId,entityRef,entityType,hasSpatialPlacement,placement}=entity;
 const location=placement&&{assertionId:placement.assertionId,status:placement.status,
    mapCompatible:placement.mapCompatible,observedAt:placement.observedAt,
    currentPresence:placement.currentPresence,...(placement.mapCompatible?{centerXYZ:placement.centerXYZ,
      radius:placement.locationUncertainty?.mapRadius??placement.radius,radiusKind:placement.radiusKind}:{})};
 // One entry per returned assertion, including earlier judgments. Keep
 // observation and validity distinct; no combining conflicting statements.
 const entries=result.map(r=>{
   const v=r.value;
   const verdict=typeof v==='string'?v:typeof v?.verdict==='string'?v.verdict:undefined;
   return {id:r.id,predicate:r.predicate,scope:r.scope,status:r.status,semantics:r.semantics,
    observedAt:r.time?.lastObservationAt??r.observedAt,observedEndAt:r.time?.observedEndAt??r.observedEndAt,
    state:r.time?.state??r.timeState,recordedAt:r.recorded_at,revisionState:r.revisionState,
    ...(r.semantics==='entity-relation-hypothesis'||v?.targetEntity?{target:v?.targetLabel,targetId:v?.targetEntity}:{}),
    ...(verdict?{verdict}:{}),evidence:r.evidence?.map(x=>({id:x.id})),evidenceIds:r.evidenceIds};
 });
 return {status,kind,asof,knownAt,entity:{name,entityId,entityRef,entityType,hasSpatialPlacement,placement:location},
   result:entries,total,offset,hasMore,nextOffset,nextPage,openQuestionCount,linkCounts,linksHasMore};
}
function create(){
 const delivered=new Map();
 function check(tool,args,view,pages,scope){
   if(!pages?.keep||view?.status!=='ok')return;
   const subject=tool==='get_knowledge'&&args.kind==='entity'&&view.kind==='entity'&&view.entity?.entityId&&
      !args.includeCorrected&&view.result?.length&&!view.result.some(x=>x.correction);
   const sense=args.detail==='full'&&tool==='sense_reference'&&args.senseRequestId&&view.kind==='ask_decision'&&
      args.senseRequestId===view.senseRequestId;
   if(!subject&&!sense)return;
   const required=[...new Set(scope)].sort();
   const key=hash(JSON.stringify([tool,Object.entries(args).sort(([a],[b])=>a.localeCompare(b)),required]));
   const digest=fingerprint(view);
   const prior=delivered.get(key);
   const count=prior?.digest===digest?prior.count:0;
   const seen={commit(){delivered.set(key,{digest,count:count+1})}};
   if(!count)return seen;
   const compact=subject?overview(view):require('./working-view.cjs').reference(view);
   if(!compact)return;
   const original=JSON.stringify(view);
   const repeated={previousDeliveries:count,originalBytes:bytes(original),
      meaning:'Rechecked. The same records were returned in this tool session. Lookup time, sample ages and navigation windows may have advanced. This page is an index. Recorded claims can be mistaken. Use get_knowledge with fullRead for the exact fresh result including evidence and limitations. Only another observation can supply new sensory evidence.'};
   const index={...compact,detail:'index',repeated,...(args.detail!=='full'&&view.fullRead?{completeHistory:view.fullRead}:{})};
   if(bytes(JSON.stringify(index))+256>=bytes(original))return seen;
   const fullRead=pages.keep(tool,original,required,pages.reopen?.(tool,args,view));
   return {...seen,index:{...index,fullRead}};
 }
 return {check};
}
module.exports={create,fingerprint};
