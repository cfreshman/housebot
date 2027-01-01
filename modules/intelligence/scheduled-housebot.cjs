/* Select the workload for a native scheduled binding, never from model input.
 * A dedicated role loads the canonical file through the same implementation
 * as get_housebot_prompt. No tool arguments, sensor results or media logged.
 */
const {readFileSync,appendFileSync}=require('node:fs');
const {resolve}=require('node:path');
const prompt=require('./housebot-prompt-tool.cjs');
// Each native scheduled invocation owns one MCP child. Count only successful
// media calls in that child. A call can read an old sample or an entire clip.
const openedAt=new Date().toISOString();
const completed={ask_decision:0,best_position_object:0,describe_scene:0,sense_audio:0,sense_segment:0,sense_reference:0,sense_history:0,propose_knowledge:0,pin_spatial_thing:0,trigraph_state:0,get_knowledge:0,sense_camera:0,sense_capabilities:0,get_housebot_prompt:0};
const failures={};
const inputLedger=require('./wake-inputs.cjs').inputLedger();
let mediaCalls=0;
let history,roleVersion,reportFeedback,boundRun,serviceConfig;
function receiptTimes(frame,now){
 if(!frame)return [];
 const sources=new Map();
 function add(type,source,t){
  if(typeof t!=='string'||!Number.isFinite(Date.parse(t)))return;
  const key=JSON.stringify([type,source]);
  const prior=sources.get(key)||{type,source,firstAt:t,lastAt:t};
  if(Date.parse(t)<Date.parse(prior.firstAt))prior.firstAt=t;
  if(Date.parse(t)>Date.parse(prior.lastAt))prior.lastAt=t;
  sources.set(key,prior);
 }
 const audio=frame.audioCoverage;
 if(audio?.actualStartAt&&audio?.actualEndAt){
  add('audio',audio.source,audio.actualStartAt);
  add('audio',audio.source,audio.actualEndAt);
 }
 if(Array.isArray(frame.views)&&frame.views.length){
  for(const v of frame.views)add('image',v.source,v.observedAt);
 }else if(!sources.size){
  add('image',frame.source,frame.observedAt);
 }
 return [...sources.values()].map(r=>({...r,ageOfLastSampleSeconds:(now-Date.parse(r.lastAt))/1000}));
}
function failed(operation){
 if(Object.hasOwn(completed,operation))failures[operation]=(failures[operation]||0)+1;
}
// Public readbacks on this client. A later failure cannot erase a
// confirmed submission. "Completed" counts calls and can include no-ops.
function receiptSummary(){
 const claims=new Set(),placements=new Set();
 let latestClaim,latestPlacement,active;
 function record(run,tool,result){
   if(!run)return;
   if(run!==active){
     claims.clear();placements.clear();latestClaim=latestPlacement=undefined;active=run;
   }
   const matched=result?.commitCheck?.status==='matched';
   if(matched&&tool==='propose_knowledge'&&result.status==='proposed'&&result.duplicate===false&&
      /^[0-9a-f]{64}$/.test(result.assertionId)){
     claims.add(result.assertionId);latestClaim=result.assertionId;
   }
   if(matched&&tool==='pin_spatial_thing'&&result.status==='pinned'&&
       result.commitCheck.writerRecorded===true&&/^[0-9a-f]{64}$/.test(result.revisionId)){
     placements.add(result.revisionId);latestPlacement=result.revisionId;
   }
   if(!claims.size&&!placements.size)return;
   const expanded=['unavailable','failed','error'].includes(result.status)||tool==='get_housebot_prompt';
   return {newClaimReceipts:claims.size,distinctPlacementReceipts:placements.size,
      ...(expanded?{latestClaim,latestPlacement,
        meaning:'Confirmed earlier in this client, including any earlier step before this lookup. A later unavailable sample does not undo saved work. One subject may have several revisions. Read a receipt with get_knowledge kind assertion using its ID.'}:{})};
 }
 return {record};
}
const receipts=receiptSummary();
// Compare the current already-published camera broker receipt with actual
// images previously delivered on this client. This is metadata only: no
// camera/provider call, observation, identity or action is implied.
const progressReads=new Set(['get_knowledge','trigraph_state','sense_history','sense_reference','get_housebot_prompt']);
function reportedRawProgress(state,allowed,latest,now=Date.now(),read=readFileSync){
 if(typeof state!=='string'||!state||!Array.isArray(allowed)||!allowed.length)return;
 const eligible=[...new Set(allowed.filter(s=>typeof s==='string'&&s))];
 if(!eligible.length)return;
 const basis='Existing camera broker metadata only, not a delivered image. Actual sensing rechecks original bytes and scope. Latest raw geometry eligibility and the last exact calibrated sample time describe separate observations.';
 let report;
 try{report=JSON.parse(read(resolve(state,'local-clip-ring','status.json'),'utf8').replace(/^\uFEFF/,''))}catch{return {status:'unavailable',basis};}
 const at=Date.parse(report?.at),retention=report?.retentionSeconds;
 if(report?.schema!==1||!Number.isFinite(at)||!report.sources||typeof report.sources!=='object'||Array.isArray(report.sources))return {status:'unavailable',basis};
 const validRetention=Number.isFinite(retention)&&retention>0;
 const reportAgeSeconds=(now-at)/1000;
 const calibrated=report.lastExactCalibratedSamples;
 const sources=eligible.flatMap(source=>{
  const lastExact=calibrated&&typeof calibrated==='object'&&Object.hasOwn(calibrated,source)?calibrated[source]:null;
  const exactAt=typeof lastExact==='string'?Date.parse(lastExact):NaN;
  const exact=Number.isFinite(exactAt)?{lastExactCalibratedObservedAt:lastExact,lastExactCalibratedAgeSeconds:(now-exactAt)/1000}:{};
  if(!Object.hasOwn(report.sources,source))return Number.isFinite(exactAt)?[{source,status:'raw-not-reported',...exact}]:[];
  const m=report.sources[source],t=Date.parse(m?.observedAt);
  if(!Number.isFinite(t)||!/^[a-f0-9]{64}$/i.test(m?.sha256||''))return [{source,status:'unknown',...exact}];
  const last=latest.get(source),age=(now-t)/1000;
  return [{source,publishedObservedAt:m.observedAt,lastDeliveredObservedAt:last||null,publishedAgeSeconds:age,...exact,
    newerThanLastDelivered:last?Date.parse(last)<t:null,notYetDeliveredOnClient:!last,
    reportedWithinRetention:validRetention?reportAgeSeconds>=0&&reportAgeSeconds<=retention&&age>=0&&age<=retention:null,
    ...(typeof m.worldGeometryEligible==='boolean'?{worldGeometryEligible:m.worldGeometryEligible}:{})}];
 });
 return {status:validRetention&&(reportAgeSeconds<0||reportAgeSeconds>retention)?'stale-report':'reported',brokerReportedAt:report.at,reportAgeSeconds,
   ...(validRetention?{reportedRetentionSeconds:retention}:{}),sources,
   notReportedSourceCount:eligible.filter(s=>!Object.hasOwn(report.sources,s)).length,basis};
}
function wakeContext(run,operation,args={},result={},availability){
 const segment=operation==='sense_segment';
 const locate=operation==='best_position_object',archived=locate&&!!(args.decisionEvidenceIds?.length||args.geometryId);
 const retained=!!(args.references?.length||segment&&(args.artifactId||args.geometryId||args.senseRequestId));
 const media=operation==='describe_scene'||operation==='sense_audio'||segment||(locate&&!archived)||
   (operation==='ask_decision'&&!!(args.source||args.video||args.images||args.worldRegion||retained));
 if(['unavailable','error','failed'].includes(result.status))failed(operation);
 else{
   if(media)mediaCalls++;
   if(Object.hasOwn(completed,operation))completed[operation]++;
 }
 const delivered=media&&result.newVideoObservation!==false&&result.frame&&
   !['unavailable','error','failed'].includes(result.status);
 const counts={completedOnThisClient:{...completed},failuresOnThisClient:{...failures}};
 const confirmedOnThisClient=receipts.record(run,operation,result);
 const now=Date.now();
 const rawSourceProgress=progressReads.has(operation)&&availability?reportedRawProgress(availability.state,availability.authorizedSources,inputLedger.latestImages(),now):undefined;
 const past=operation==='get_housebot_prompt'&&history?{
   previousRuns:{...history,latestPriorObservations:history.latestPriorObservations?.map(item=>({
     ...item,ageSeconds:Math.round((now-Date.parse(item.observedAt))/1000)
   }))}
 }:{};
 return {run,clientOpenedAt:openedAt,servedAt:new Date(now).toISOString(),...past,
         mediaCallsOnThisClient:mediaCalls,...counts,confirmedOnThisClient,
         ...(rawSourceProgress?{rawSourceProgress}:{}),
         ...(media?{inputWindows:receiptTimes(result.frame,now)}:{}),
         ...(delivered?{inputUseOnThisClient:inputLedger.observe(result.frame)}:{}),
         ...(reportFeedback&&delivered?{priorOutcomeCheck:reportFeedback}:{}),
         ...(retained?{analysisAt:new Date(now).toISOString(),inputOrigin:'retained reference'}:{}),
         responseOrigin:result.newVideoObservation===false?'no-new-video':
           archived||operation==='get_knowledge'||operation==='sense_reference'||operation==='sense_history'?'stored-history':
           retained?'recorded-input':segment?'segmentation':
           media?'media-request':operation==='get_housebot_prompt'?'definition':'workspace',
         timeBasis:media?'UTC receiver and audio sample times. Descriptions refer to the samples, which may have gaps and may predate delivery.':
           'UTC. Use observation times for evidence age. Reading memory does not refresh a sample.'};
}
function role(agent,run){
 if(!agent||!run)return false;
 const profiles=JSON.parse(readFileSync(resolve(__dirname,'../messages/pi-agent-profiles.json'),'utf8').replace(/^\uFEFF/,''));
 return profiles.some(p=>p.id===agent&&p.scheduledContext==='housebot');
}
function record(cfg,agent,run,operation,status,version,reason){
 if(!run||!agent||!cfg?.state)return;
 try{
  appendFileSync(resolve(cfg.state,'../research/question-loop-stage/prompt-delivery.jsonl'),
   JSON.stringify({at:new Date().toISOString(),agent,run,operation,status,version,reason})+'\n');
 }catch{} // A diagnostic write cannot cause an observation to be lost.
}
async function core({agent,run,bridge,z,readConfig}){
 const cfg=readConfig();
 if(!cfg?.enabled)throw Error('Scheduled Housebot context is unavailable.');
 const verify=async()=>{
  const active=await bridge('automation_context');
  if(!active.active||active.id!==run||active.agent!=='pi/'+agent)throw Error('Scheduled Housebot assignment is inactive.');
 };
 try{
  await verify();
  const current=await prompt.query(z,{full:true},cfg);
  history=cfg.trigraphFirst===true?null:require('./wake-evidence.cjs').previousEvidence(cfg.knowledgeDb,agent,run);
  await verify();
  serviceConfig={enabled:cfg.enabled,localModelResidency:cfg.localModelResidency,describeSceneScript:cfg.describeSceneScript};
  roleVersion=current.version;
  boundRun=run;
  const note={name:'housebot-definition',layer:'core',source:'get_housebot_prompt '+current.version,note:current.definition};
  const timing={name:'housebot-wake',layer:'core',source:'scheduled client clock',
    note:'The first Housebot tool result carries this run\'s wakeContext and prior observation times. get_housebot_prompt also returns them.'};
  // Core memory is replaced at each authenticated wake. Keep changing register
  // data outside the hashed, canonical instruction block.
  if(cfg.knowledgeDb&&cfg.trigraphFirst!==true){
    try{
      const view=require(resolve(require('node:path').dirname(cfg.knowledgeDb),'../cognition/inventory.cjs')).brief(cfg.knowledgeDb,run,agent);
      timing.note+='\n'+view.note;
      record(cfg,agent,run,'inventory','served',view.revision);
    }catch{
      record(cfg,agent,run,'inventory','unavailable');
    }
  }
  require('./wake-outcome.cjs').open(cfg,agent,run,current.version);
  const feedbackModule=require('./wake-feedback.cjs');
  reportFeedback=cfg.trigraphFirst===true?null:feedbackModule.feedback(cfg,agent,run);
  const nextAction=feedbackModule.feedbackNote(reportFeedback);
  // The durable scheduled binding copies timing.note into its core_memory
  // section before the model receives its input. Do not wait for a tool
  // result, particularly when the previous wakes had no tool operations.
  if(nextAction){
    timing.note+='\n'+nextAction;
    record(cfg,agent,run,'wake-feedback','served',current.version,reportFeedback.kind);
  }
  if(history)record(cfg,agent,run,'previous-evidence',history.status,current.version,history.reason);
  record(cfg,agent,run,'scheduled-core','served',current.version);
  return {items:[note,timing],scheduledContext:'housebot',version:current.version,wakeContext:firstTiming(run)};
 }catch(error){
  record(cfg,agent,run,'scheduled-core','unavailable');
  throw error;
 }
}
function recordRead(cfg,agent,run,kind,response,stage,original,detail,elapsedMs,diagnostics){
 if(!run||!agent||!cfg?.state)return;
 try{
  // Separate one-line counters for natural scheduled knowledge reads.
  // No query text, claims, evidence IDs, sensor values or model output.
  const rows=Array.isArray(response?.result)?response.result:
     Array.isArray(response?.observations)?response.observations:[];
  const counts={
   schema:2,
   citationLinks:response?.filing?.edges,
   indexedDecisions:response?.filing?.status==='checked'?rows.filter(x=>x.citedBy?.length).length:undefined,
   filingStatus:response?.filing?.status,
   primaryResultsPresent:Array.isArray(response?.result)||Array.isArray(response?.observations),
   linkedEarlierObservations:rows.filter(x=>x?.earlierObservation).length,
   at:new Date().toISOString(),agent,run,kind:kind||'decision',
   status:stage?'failed-'+stage:response?.status==='unavailable'?'unavailable':'returned',
   diagnostics,rows:rows.length,unresolved:response?.resolved===false,
   responseBytes:response?Buffer.byteLength(JSON.stringify(response),'utf8'):null,
   fullBytes:original?Buffer.byteLength(JSON.stringify(original),'utf8'):null,
   requestedView:detail||'default',returnedView:response?.detail||'full',elapsedMs,
   relatedCandidates:(response?.related||response?.candidates||[]).length,
   citedSamplesShown:(response?.propertyHistory||[]).reduce((n,x)=>n+(x.recentEvidence?.length||0),0),
   offersNextPage:!!response?.nextPage,
   forecastItems:(response?.expectationReview?.items||[]).length,
   measurementCandidates:(response?.similarMeasurements?.length||0)+
     (kind==='expectations'?rows:(response?.expectationReview?.items||[]))
       .reduce((n,item)=>n+(item.similarMeasurements?.length||0),0),
   postFilingMatches:(kind==='expectations'?rows:(response?.expectationReview?.items||[]))
      .filter(item=>item.laterReceiptCount>0).length,
   leads:response?.uncitedScenes?.length??0,
   sharedProperties:response?.sharedWork?.sharedProperties?.length??0,
   keywordHistory:response?.mode==='keyword-history',
   indexOrder:kind==='index'?response?.order:undefined,
   subjectFilter:response?.mode==='keyword-history'?response.entityFilter:undefined,
   unconnectedNames:response?.sharedWork?.oldestUnconnectedNames?.length??0,
   multiSource:kind==='scenes'?rows.filter(row=>new Set(row.samples?.map(s=>s.source)).size>1).length:0,
   shared:response?.sharedObservations?.length??0
  };
  appendFileSync(resolve(cfg.state,'../research/question-loop-stage/knowledge-read-metrics.jsonl'),
   JSON.stringify(counts)+'\n');
 }catch{}
}
function firstTiming(run){
 if(!run||boundRun!==run||!roleVersion)return;
 const now=Date.now();
 const serviceReport=require('./agent-readiness.cjs').reported(serviceConfig);
 return {run,version:roleVersion,clientOpenedAt:openedAt,servedAt:new Date(now).toISOString(),
   ...(serviceReport?{serviceReport}:{}),
   previousRuns:history?{...history,latestPriorObservations:history.latestPriorObservations?.map(item=>({
     ...item,ageSeconds:Math.round((now-Date.parse(item.observedAt))/1000)
   }))}:undefined};
}
module.exports={role,record,core,recordRead,wakeContext,reportedRawProgress,failed,firstTiming,version:()=>roleVersion};
