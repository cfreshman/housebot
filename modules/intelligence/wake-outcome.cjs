/* One current metadata snapshot per native scheduled Housebot binding.
 * Material returned by the model is deliberately absent. These are tool
 * outcomes, not an assertion that the model read or interpreted them well.
 */
const {readFileSync,writeFileSync,mkdirSync,renameSync}=require('node:fs');
const {resolve,dirname}=require('node:path');
const {randomUUID}=require('node:crypto');
const uuid=s=>typeof s==='string'&&/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(s);
function location(state,run){
 if(!uuid(run)||!state)throw Error('Invalid wake identifier');
 return resolve(state,'../research/question-loop-stage/wake-outcomes',run+'.json');
}
let session;
function describe(record,at){
 const observations=record.observationWindows.map(w=>{
   const age=Math.round((at-Date.parse(w.lastAt))/1000);
   const range=w.firstAt===w.lastAt?w.firstAt:w.firstAt+' to '+w.lastAt;
   return w.source+' ('+w.type+') · '+range+' · latest input age '+age+' s';
 });
 const failures=Object.values(record.failed).reduce((a,b)=>a+b,0);
 const unavailable=Object.values(record.unavailable).reduce((a,b)=>a+b,0);
 return [
   'Scheduled activity as of '+new Date(at).toISOString()+' · '+record.agent.slice(0,8)+' / '+record.run.slice(0,8),
   ...observations,
   record.storedMediaReceipts+' media receipts · '+record.knowledgeReads+' history reads · '+
      record.newNamedClaims+' graph property/relation writes · '+(record.withdrawals?record.withdrawals+' withdrawals · ':'')+record.pinReceipts+' pin receipts',
   (record.completed.ask_decision||0)+' decision calls · '+(record.completed.propose_knowledge||0)+
      ' graph update calls · '+failures+' failed calls · '+unavailable+' unavailable results',
   ...(record.unacknowledgedCommits?[record.unacknowledgedCommits+' graph writes confirmed in the ledger without a successful reply.']:[]),
   'Input times are UTC. Gaps are possible. These are tool records, separate from the model’s interpretation.'
 ].join('\n');
}
function save(){
 const {record,file}=session;
 record.updatedAt=new Date().toISOString();
 record.activitySummary=describe(record,Date.parse(record.updatedAt));
 const temp=file+'.'+randomUUID()+'.tmp';
 try{
  writeFileSync(temp,JSON.stringify(record),{encoding:'utf8',flag:'wx'});
  renameSync(temp,file);
 }catch{record.snapshotWriteFailure=true;}
}
function open(cfg,agent,run,version){
 if(session||!uuid(run)||!uuid(agent))return;
 try{
  const file=location(cfg.state,run);
  mkdirSync(dirname(file),{recursive:true});
  let prior=null;
  try{
   prior=JSON.parse(readFileSync(file,'utf8'));
   if(prior.schema!==1||prior.agent!==agent||prior.run!==run)return;
  }catch(error){if(error.code!=='ENOENT')return;}
  const record=prior||{schema:1,agent,run,version,openedAt:new Date().toISOString(),
    completed:{},unavailable:{},failed:{},inFlight:{},mediaCalls:0,storedMediaReceipts:0,
    newNamedClaims:0,duplicateClaims:0,conditionalPredictions:0,corrections:0,
    pinReceipts:0,knowledgeReads:0,knowledgeBytes:0,observationWindows:[],clientCount:0,
    receiptIds:[],claimIds:[],
    scope:'Native scheduled Housebot tools. Counts are operations and accepted records, not verified facts or distinct events.'};
  if(prior){
   // The scheduler admits one client at a time. Reopening after an interrupted
   // transport preserves completed actions and flags any unknown outcomes.
   if(Object.keys(prior.inFlight).length||!prior.receiptIds||!prior.claimIds)record.incomplete=true;
   record.inFlight={};
   record.lastReopenedAt=new Date().toISOString();
   record.lastCheckedVersion=version;
  }
  record.clientCount=(record.clientCount??1)+1;
  const ids=new Set(record.receiptIds||[]),seen=new Set(record.claimIds||[]);
  session={record,file,ids,seen,knowledgeDb:cfg.knowledgeDb,priorUnindexed:Math.max(0,record.storedMediaReceipts-ids.size)};
  try{session.observer=require('./investigation-trace.cjs').open(file,record)}catch{record.traceUnavailable=true}
  save();
 }catch{}
}
function start(action,args){
 if(!session)return;
 const r=session.record;
 if(!r.firstRequestAt)r.firstRequestAt=new Date().toISOString();
 r.inFlight[action]=(r.inFlight[action]||0)+1;
 save();
 try{return session.observer?.start(action,args)}catch{r.traceMiss=(r.traceMiss||0)+1}
}
function complete(action,result,context,failed=false,view=result,trace,packet,code){
 if(!session)return;
 try{session.observer?.finish(trace,result,failed,packet,context,code)}catch{session.record.traceMiss=(session.record.traceMiss||0)+1}
 try{
  const r=session.record;
  if(r.inFlight[action]>1)r.inFlight[action]--;
  else delete r.inFlight[action];
  const counts=failed?r.failed:['unavailable','error','failed'].includes(result?.status)?r.unavailable:r.completed;
  counts[action]=(counts[action]||0)+1;
  if(counts===r.completed){
   if(action==='ask_decision'&&result?.measurementComparison){
     const items=Object.values(result.measurementComparison).filter(x=>x?.priorEvidenceId);
     r.reusedQuestions=(r.reusedQuestions||0)+items.length;
     r.sameMeasurementDefinition=(r.sameMeasurementDefinition||0)+items.filter(x=>x.sameQuestion).length;
   }
   if(action==='ask_decision'&&result?.knowledgeIndex){
    const x=result.knowledgeIndex;
    r.decisionIndex??={imported:0,recovered:0,deferred:0,repairFailures:0,elapsedMs:0};
    const m=r.decisionIndex;
    m.imported+=x.imported||0;
    m.recovered+=x.recovered||0;
    m.elapsedMs+=x.elapsedMs||0;
    if(x.status!=='indexed'){m.deferred++;m.lastReason=x.reason||'unavailable'}
    if(x.catchup==='deferred')m.repairFailures++;
   }
   if(action==='trigraph_state'){r.graphReads=(r.graphReads||0)+1;r.graphBytes=(r.graphBytes||0)+Buffer.byteLength(JSON.stringify(view)||'','utf8');}
   if(action==='get_knowledge'){
    r.knowledgeReads++;
    if(!result?.continuation)r.knowledgeBytes+=Buffer.byteLength(JSON.stringify(view)||'','utf8');
   }
   if(action==='get_housebot_prompt'&&result?.version)r.lastCheckedVersion=result.version;
   if(['media-request','recorded-input','segmentation'].includes(context?.responseOrigin)){
    r.mediaCalls++;
    if(context.priorOutcomeCheck)r.repeatedPriorReports=true;
    if(context.responseOrigin==='recorded-input')r.reexaminations=(r.reexaminations||0)+1;
    if(action==='sense_segment')r.segmentations=(r.segmentations||0)+1;
    const use=context.inputUseOnThisClient;
    if(use){
      r.accountedMediaCalls=(r.accountedMediaCalls||0)+1;
      r.identifiedInputs=(r.identifiedInputs||0)+use.thisResponseIdentified;
      r.inputsAlreadyReturned=(r.inputsAlreadyReturned||0)+use.alreadyReturnedOnClient;
    }
    for(const id of [result?.evidenceId,...Object.values(result?.evidenceIds||{})])
      if(typeof id==='string'&&/^[a-f0-9]{64}$/.test(id)&&result?.persisted!==false)session.ids.add(id);
    r.receiptIds=[...session.ids];
    r.storedMediaReceipts=session.priorUnindexed+session.ids.size;
    for(const sample of context.inputWindows||[]){
     const {source,type,firstAt,lastAt}=sample;
     if(!source)continue;
     let entry=r.observationWindows.find(w=>w.source===source&&w.type===type);
     if(!entry)r.observationWindows.push(entry={source,type,firstAt,lastAt,requests:0});
     entry.requests++;
     if(Date.parse(firstAt)<Date.parse(entry.firstAt))entry.firstAt=firstAt;
     if(Date.parse(lastAt)>Date.parse(entry.lastAt))entry.lastAt=lastAt;
    }
   }
   if(action==='propose_knowledge'&&result?.status==='withdrawn'&&!result.duplicate){
    r.withdrawals=(r.withdrawals||0)+1;
    const check=result.commitCheck?.status||'not-recorded';
    r.commitChecks??={};
    r.commitChecks[check]=(r.commitChecks[check]||0)+1;
   }
   if(action==='propose_knowledge'&&result?.status==='proposed'&&result.assertionId){
    const check=result.commitCheck?.status||'not-recorded';
    r.commitChecks??={};
    r.commitChecks[check]=(r.commitChecks[check]||0)+1;
    if(result.duplicate||session.seen.has(result.assertionId))r.duplicateClaims++;
    else{
      session.seen.add(result.assertionId);
      r.claimIds=[...session.seen];
      r.newNamedClaims++;
      if(result.questionId)r.questionsOpened=(r.questionsOpened||0)+1;
      if(result.resolvedQuestionId)r.questionsResolved=(r.questionsResolved||0)+1;
      if((result.relation||result.observation)?.forecast?.expectation)r.conditionalPredictions++;
      if((result.relation||result.observation)?.observedChange)r.reportedChanges=(r.reportedChanges||0)+1;
    }
    if(result.correction&&!result.correction.duplicate)r.corrections++;
   }
   if(action==='pin_spatial_thing'&&result?.status==='pinned'){
     r.pinReceipts++;
     const check=result.commitCheck?.status||'not-recorded';
     r.pinCommitChecks??={};
     r.pinCommitChecks[check]=(r.pinCommitChecks[check]||0)+1;
   }
  }
  if(action==='propose_knowledge'&&r.failed.propose_knowledge&&!r.inFlight.propose_knowledge){
    require('./claim-accounting.cjs').reconcile(r,session.knowledgeDb);
    session.seen=new Set(r.claimIds);
  }
  save();
 }catch{session.record.incomplete=true;save()}
}
function read(agent,run){
 try{
  const cfg=JSON.parse(readFileSync(resolve(__dirname,'../work/housebot-sensing/neutrino-decision-config.json'),'utf8').replace(/^\uFEFF/,''));
  const r=JSON.parse(readFileSync(location(cfg.state,run),'utf8'));
  if(r.schema!==1||r.run!==run||r.agent!==agent)return null;
  require('./claim-accounting.cjs').reconcile(r,cfg.knowledgeDb);
  const {receiptIds,claimIds,...summary}=r;
  const now=Date.now();
  return {...summary,settledAt:new Date(now).toISOString(),activitySummary:describe(r,now),
    observationWindows:r.observationWindows.map(w=>({...w,lastInputAgeSeconds:(now-Date.parse(w.lastAt))/1000})),
    incomplete:!!(r.incomplete||r.snapshotWriteFailure||Object.keys(r.inFlight).length)};
 }catch{return null}
}
function delivery(report,continuation=false){
 if(!session)return;
 const r=session.record;
 r.delivery??={checked:0,multipart:0,continuations:0,lastPages:0,largestPageBytes:0,largestEnvelopeBytes:0};
 const d=r.delivery;
 if(report.timing){
   d.wakeTimingOnFirstResponse=true;
   // Record only the published states from this delivered envelope. Never
   // infer delivery from the current supervisor state at a later time.
   try{
     const payload=JSON.parse(report.text);
     const stamp=payload.wakeContext?.serviceReport||payload.fields?.find(x=>
       x.path?.length===1&&x.path[0]==='wakeContext')?.value?.serviceReport;
     if(stamp&&Number.isFinite(Date.parse(stamp.reportedAt))&&
        [stamp.decision,stamp.descriptionService].every(s=>typeof s==='string'&&/^[a-z-]+$/.test(s))){
       d.initialServiceReport={reportedAt:stamp.reportedAt,ageMs:stamp.ageMs,
          decision:stamp.decision,descriptionService:stamp.descriptionService};
     }
   }catch{/* A missing delivery receipt never becomes a positive result. */}
 }
 if(continuation){
  d.continuations++;
  if(report.number===report.total)d.lastPages++;
  const reached=report.delivery.seen;
  if(!reached.has(report.number)){
    reached.add(report.number);
    if(reached.size===report.total)d.fullyRetrieved=(d.fullyRetrieved||0)+1;
  }
 }else{
  d.checked++;
  if(report.pages>1)d.multipart++;
  d.largestPageBytes=Math.max(d.largestPageBytes,report.largest);
  d.largestEnvelopeBytes=Math.max(d.largestEnvelopeBytes,report.bytes);
 }
 d.deliveredBytes=(d.deliveredBytes||0)+Buffer.byteLength(report.text,'utf8');
}
function guidance(d={}){
 if(!session)return;
 const m=session.record.association??={calls:0,suggestions:0,failures:0,milliseconds:0,recorded:0};
 if(d.event)m.calls++;
 if(d.selected)m.selectionCalls=(m.selectionCalls||0)+1;
 if(d.keys)m.selectionOffers=(m.selectionOffers||0)+d.keys;
 if(d.revisited)m.linkedRevisits=(m.linkedRevisits||0)+d.revisited;
 if(d.revisitMiss)m.revisitReadFailures=(m.revisitReadFailures||0)+1;
 if(d.comparisons)m.priorObservations=(m.priorObservations||0)+d.comparisons;
 if(d.skippedPreviouslyOffered){
   const skipped=new Set(m.previousCuesSkipped||[]);
   for(const key of d.skippedPreviouslyOffered)skipped.add(key);
   m.previousCuesSkipped=[...skipped];
 }
 if(d.considered)m.judgmentsCompared=(m.judgmentsCompared||0)+d.considered;
 if(d.relationPrompt)m.relationshipOpportunities=(m.relationshipOpportunities||0)+1;
 if(d.precedentUnavailable)m.precedentUnavailable=(m.precedentUnavailable||0)+1;
 if(d.catalogError)m.catalogErrors=(m.catalogErrors||0)+1;
 if(d.catalog){
   m.catalogTargets=(m.catalogTargets||0)+d.catalog.targets;
   m.catalogOptions=(m.catalogOptions||0)+d.catalog.options;
   m.exactNames=(m.exactNames||0)+d.catalog.exact;
 }
 if(Array.isArray(d.cues)&&d.cues.length){
   const cues=new Set(m.deliveredCues||[]);
   for(const ref of d.cues)cues.add(ref);
   m.deliveredCues=[...cues];
   try{
     require('./cue-memory.cjs').remember(dirname(session.file),session.record.agent,
        session.record.run,new Date().toISOString(),d.cues);
   }catch{m.cueWriteMiss=(m.cueWriteMiss||0)+1}
 }
 m.suggestions+=d.offered||0;
 if(d.procedures==='recorded')m.recorded++;
 if(d.error||d.procedures==='failed')m.failures++;
 for(const field of ['knowledgeStatus','signalStatus','learnedStatus']){
    if(d[field]==='unavailable')m[field+'Missing']=(m[field+'Missing']||0)+1;
 }
 m.milliseconds+=d.elapsedMs||0;
}
module.exports={open,start,complete,read,delivery,guidance,location};
