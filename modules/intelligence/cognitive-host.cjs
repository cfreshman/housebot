'use strict';
// One host per scheduled tool client. No background model and no changes to the
// model's evidence. Binding values come from authenticated tool responses.
const {readFileSync,existsSync}=require('node:fs');
const {resolve,dirname}=require('node:path');
const {createHash,randomUUID}=require('node:crypto');
const {performance}=require('node:perf_hooks');
const {grant}=require('./sensory-tools.cjs');
const json=path=>JSON.parse(readFileSync(path,'utf8').replace(/^\uFEFF/,''));
const sha=data=>createHash('sha256').update(data).digest('hex');
const array=v=>Array.isArray(v)?v:[];
const unique=values=>[...new Set(values.filter(v=>typeof v==='string'&&v.length))];
const ids=values=>unique(values).filter(v=>/^[a-f0-9]{64}$/.test(v));
function signals(cfg,allowed,capabilities,historical=false){
 const file=resolve(cfg.state,'sensory-cues/active.json');
 if(!existsSync(file))return [];
 const body=json(file);
 if(body.schema!==1||!Array.isArray(body.cues))throw Error('Unexpected cue schema');
 let map;
 const current=body.cues.flatMap(s=>{
  if(!s?.id||!array(s.sources).every(v=>allowed.includes(v)))return [];
  if(s.mapTransformSha256){
    map??=sha(readFileSync(resolve(cfg.state,'calibration/reference-display-transform.json')));
    if(map!==s.mapTransformSha256)return [];
  }
  const actions=array(s.actions).filter(a=>capabilities.includes(a?.tool)&&
    (!a.args?.source||allowed.includes(a.args.source)));
  return [{...s,schema:1,entityIds:s.entityIds??s.subjectIds??[],
    suggestedAction:s.suggestedAction??actions[0]?.tool,actions}];
 });
 return require('./placement-options.cjs').bind(current,cfg.knowledgeDb,allowed,historical);
}
const hosts=new WeakMap();
function create({cfg,agent,run,catalogDefinitions,channel}){
 const base=resolve(dirname(cfg.knowledgeDb),'../cognition');
 const directory=resolve(dirname(cfg.knowledgeDb),'../question-loop-stage/procedures');
 const {recall}=require(resolve(base,'recall.cjs'));
 const role=json(resolve(__dirname,'../messages/pi-agent-profiles.json')).find(p=>p.id===agent);
 const model=role?.model;
 const toolRevision=sha(['decision-knowledge-registration.cjs','cognitive-host.cjs','decision-tool.cjs','discovery-query.cjs','proposal-group.cjs','decision-history.cjs',
   'best-position-object.cjs','object-bearing.cjs','pin-answer.cjs','priority-tool.cjs','scheduled-housebot.cjs','investigation-trace.cjs',
   'spatial-tool.cjs','spatial-pin-tool.cjs','describe-scene-tool.cjs','sensory-tools.cjs','scheduled-pages.cjs','recording-options.cjs',
   ...['reference-paths.cjs','repeated-judgments.cjs','history-view.cjs','replay-options.cjs','procedures.cjs','consolidate.cjs','inventory.cjs','entity-priorities.cjs','learning-progress.cjs','observation-recall.cjs','recall.cjs','history-paths.cjs','remembered-evidence.cjs','unrepresented-inputs.cjs','motion-recall.cjs','catalog-experience.cjs','repeat-observations.cjs','region-leads.cjs'].map(x=>resolve(base,x)).filter(existsSync)].map(f=>sha(readFileSync(resolve(__dirname,f)))).join('|'));
 const skillsFile=resolve(base,'instincts.json');
 const pointerFile=resolve(base,'reference-paths.cjs');
 const pointers=existsSync(pointerFile)?require(pointerFile):null;
 const recovered=require(resolve(base,'remembered-evidence.cjs'));
 const readLog=require(resolve(base,'repeat-observations.cjs')).create();
 const comparisons=require(resolve(base,'repeated-judgments.cjs')).create();
 const memoryFile=resolve(base,'procedures.cjs');
 const memory=existsSync(memoryFile)?require(memoryFile):null;
 const instincts=json(skillsFile);
 const libraryRevision=sha(JSON.stringify(instincts));
 const sourcesFor=cameras=>catalogDefinitions.some(d=>d.name==='sense_audio')
   ?grant({...cfg,authorizedSources:cameras}):unique(cameras);
 const capabilities=()=>unique(catalogDefinitions.map(d=>d.name));
 const seen=new Set(),subjects=new Map();
 let offeredAmbient=false, inspectedRevision, checkedSourceSet;
 const exposure=require('./cue-memory.cjs');
 let previous;
 function alreadyOffered(){
   try{previous??=exposure.prior(directory,agent);return previous}
   catch{return new Set()}
 }
 const clock=()=>require('./scheduled-housebot.cjs').version?.();
 const ctx=()=>({directory,agent,run,model,version:clock(),knowledgeDb:cfg.knowledgeDb});
 function lookup(input,cameras){
   const cue={...input,sources:sourcesFor(cameras),capabilities:capabilities()};
   if(cue.category==='region'&&!cue.automatic){
     if(input.entityId||input.evidenceId)throw Object.assign(Error('For region recall filter by source, query, time or paging. To follow a specific ID use sense_reference.'),{code:'HOUSEBOT_QUERY_ERROR',reason:'wrong-fields'});
     return require(resolve(base,'region-leads.cjs')).browse(cfg,cameras,input);
   }
   if(cue.category==='observation'&&!cue.automatic){
     return require(resolve(base,'observation-recall.cjs')).browse(cfg.knowledgeDb,cue);
   }
   if(cue.category==='candidate'&&!cue.automatic){
     if(!memory?.manage)return {status:'unavailable',kind:'recall',result:[],reason:'The procedure store is unavailable.'};
     const report=memory.manage({...ctx(),args:{operation:'candidates',limit:Number.MAX_SAFE_INTEGER,asof:cue.asof,knownAt:cue.knownAt}});
     if(report.status!=='ok')return {status:'unavailable',kind:'recall',result:[],reason:'Candidate procedures unavailable.'};
     const pending=report.result.filter(v=>v.strategy&&v.recordedExamples>0&&!v.referenceOnly).map(v=>({
       ...v.strategy,id:v.candidateId,kind:'candidate',observedAt:v.lastAt,
       examples:v.recordedExamples,
       basis:'Observed procedure. Recorded examples establish use, not task success or transfer.',
       ...(cue.capabilities.includes('manage_skill')?{review:{tool:'manage_skill',args:v.exampleAccess}}:{})
     }));
     const result=recall({knowledgeDb:cfg.knowledgeDb,strategies:pending,signals:[],
         cue:{...cue,asof:report.asof,knownAt:report.knownAt}});
     if(report.historyStatus)result.historyStatus=report.historyStatus;
     return result;
   }
   let local=[],live=[],skillStatus,signalStatus;
   try{
     if(typeof memory?.learned==='function')local=memory.learned({directory,asof:cue.asof,knownAt:cue.knownAt});
     else skillStatus='unavailable';
   }catch{skillStatus='unavailable'}
   try{live=signals(cfg,cue.sources,cue.capabilities,!!(input.knownAt||input.asof))}catch{signalStatus='unavailable'}
   const answer=recall({knowledgeDb:cfg.knowledgeDb,strategies:[...instincts,...local],signals:live,cue});
   if(signalStatus)answer.signalStatus=signalStatus;
   if(skillStatus)answer.learnedStatus=skillStatus;
   return answer;
 }
 function explicit(args,cameras){
   const allowed=new Set(['kind','detail','query','source','category','entityId','evidenceId','asof','knownAt','limit','offset']);
   const bad=Object.keys(args).filter(k=>!allowed.has(k));
   if(bad.length)throw Object.assign(Error('For recall omit '+bad.join(', ')+'. Use query, entityId, evidenceId, category, source or time and page fields.'),{code:'HOUSEBOT_QUERY_ERROR',reason:'wrong-fields'});
   return lookup({...args,automatic:false},cameras);
 }
 // Deliberate reads can rediscover a prior option. No new ambient
 // delivery, claim, revision or changed observation time is implied.
 function registerLocations(view,cameras){
   const ids=new Set(view.result.filter(x=>x.placement==='unplaced').map(x=>x.entityId));
   if(!ids.size)return view;
   const sources=sourcesFor(cameras),caps=capabilities();
   const open=signals(cfg,sources,caps).filter(s=>s.feature==='linked-box'&&ids.has(s.placement?.entityId)&&
      s.placement?.estimate&&s.actions?.some(a=>a.tool==='pin_spatial_thing'));
   if(!open.length)return view;
   const reader=recall({knowledgeDb:cfg.knowledgeDb,strategies:[],signals:open,
     cue:{sources,capabilities:caps,orientation:true,limit:open.length,category:'opportunity'}});
   if(reader.status!=='ok'||reader.knowledgeStatus)return view;
   return {...view,result:view.result.map(r=>{
     const proposals=reader.result.filter(x=>x.placement?.entityId===r.entityId).map(x=>({
       ...x.placement.estimate,sources:x.sources,mapTransformSha256:x.mapTransformSha256,
       action:x.actions.find(a=>a.tool==='pin_spatial_thing'),uncertainty:x.uncertainty,
       possibleExisting:x.placement.possibleExisting}));
     return proposals.length?{...r,earlierEstimates:proposals}:r;
   })};
 }
 function manage(args){
   if(!memory?.manage)return {status:'unavailable',note:'No procedural store attached.'};
   return memory.manage({...ctx(),args});
 }
 function select(action,args,result,context,failed,earlier){
   const operation=args.operation||args.kind;
   if(action==='manage_skill'||operation==='recall'||operation==='page')return;
   if(failed||['error','failed','unavailable'].includes(result.status))return {event:'failure',query:action,operation};
   if(action==='manage_skill'||action==='get_housebot_prompt'||operation==='recall'||operation==='page')return;
   const hasBox=action==='ask_decision'&&array(args.questions).some(q=>q.type==='box');
   if(!hasBox&&earlier?.contradiction)
     return {event:'disagreement',operation,query:'disagreement'};
   if(action==='sense_change')return {event:'sense_change',operation,query:'registered change'};
   if(!hasBox&&array(result.sensoryReceipt?.visualChanges).length)
      return {event:'registered change',operation,query:'appearance change',source:args.source};
   if(action==='sense_history'&&!args.offset)return {event:'sense_history',operation,query:args.kind||'coverage'};
   if(action==='sense_timeline')return {event:'sense_timeline',operation,query:'activity transition'};
   if(action==='sense_graph')return {event:'sense_graph',operation,query:'signal history'};
   if(action==='sense_segment')return {event:'mask placement',operation,query:'catalog geometry',source:args.source};
   if(action==='sense_reference')return {event:'reference',operation,entityId:args.entityId,query:'artifact'};
   if(action==='sense_audio'||(action==='describe_scene'&&args.timeRange))
     return {event:'change',operation,query:args.focus||'activity',source:args.source};
   if(action==='describe_scene'){
     const fr=result.frame;
     const v=fr?.views?.length===1?fr.views[0]:fr?.views?.length?null:fr;
     const wide=!!(v?.source&&v.sha256&&!v.region&&!args.region&&!v.annotated&&!fr?.videoCoverage?.length&&
       result.status==='model_hypothesis'&&result.sensoryReceipt?.artifactIds?.length);
     return {event:'scene',operation:wide?'whole-frame':operation,query:args.focus||'discovery',source:v?.source||args.source};
   }
   if(action==='ask_decision'){
     const boxes=array(args.questions).filter(q=>q.type==='box');
     for(const q of boxes){
       const id=result.evidenceIds?.[q.id];
       if(id)subjects.set(id,q.subject);
     }
     const query=unique(array(args.questions).map(q=>q.subject)).join(' ');
     if(boxes.length)return {event:'box',query,source:args.source};
     if(args.video)return {event:'change',query,source:args.video.source};
   }
   if(action==='spatial_query'&&['raycast_scan','match_points'].includes(operation)){
     const evidenceId=args.decisionEvidenceId;
     const hit=result.pinAffordance||(operation==='match_points'&&Array.isArray(result.point));
     return {event:hit?'hit':'failure',operation,evidenceId,query:subjects.get(evidenceId)||'location',source:args.source};
   }
   if(action==='get_knowledge'&&['entity','related'].includes(operation)){
     return {event:'entity',operation,query:args.query||args.entity||'',entityId:result.entity?.entityId||args.entityId};
   }
   if(action==='get_knowledge'&&operation==='expectations'&&result.result?.length){
     return {event:'expectations',operation,entityId:args.entityId,query:args.predicate||'forecast'};
   }
 }
 function prepare(tool,args,result,context,cameras,failed=false,located,initialCameras=cameras){
   const start=performance.now();
   const earlier=tool==='ask_decision'&&!failed?comparisons.compare(args,result):undefined;
   const input=select(tool,args,result,context,failed,earlier);
   const pairs=tool==='ask_decision'&&!failed&&input?.event==='box'?
     require('./discovery-query.cjs').jointView(located,result):undefined;
   if(pairs)input.operation='same-view-pair';
   // The same observation can support two distinct actions. A rectangle
   // alone, an unresolved group or another subject's estimate cannot
   // trigger the placement procedure.
   const canLocate=tool==='ask_decision'&&!failed&&input?.event==='box'&&
      result?.persisted&&result.status==='model_hypothesis'&&
      array(located?.results).some(row=>row.status==='judged'&&
        ['standing','visible','partial'].includes(row.appearance)&&
        result.evidenceIds?.[row.visibility]===row.visibilityDecisionId&&
        result.answers?.[row.visibility]?.value===row.appearance&&
        result.answers?.[row.boxId]?.type==='box'&&
        result.evidenceIds?.[row.boxId]===row.boxDecisionId&&
        array(result.catalog?.candidates).some(c=>c.questionId===row.boxId&&
          c.decisionEvidenceId===row.boxDecisionId&&array(c.options).length));
   if(canLocate){
     if(!pairs)input.operation='located-target';
     else input.otherOperations=['located-target'];
   }
   const output=[],pending=[];
   const diagnostics={event:input?.event};
   if(input){
     const answer=lookup({...input,tool,automatic:true,limit:8,...(failed?{category:'instinct'}:{})},cameras),offered=new Set();
     for(const key of ['knowledgeStatus','learnedStatus','signalStatus'])if(answer[key])diagnostics[key]=answer[key];
     // Prefer an exact learned handoff within the strategy slot. Facts and
     // open anomalies use independent slots and keep their retrieval order.
     const available=answer.result.filter(item=>{
       if(item.kind!=='learned'||!item.basis)return true;
       if(failed)return false;
       if(canLocate&&item.routes?.some(r=>r.from===tool&&r.operation==='located-target'&&r.via==='pin_spatial_thing'))return true;
       if(!item.routes?.some(r=>r.from===tool&&r.operation===input.operation))return false;
       if(tool==='sense_history')return !!pointers?.offered(result,args.exampleArtifactId)?.historyArtifacts?.length;
       if(tool==='ask_decision')return !!pairs&&input.operation==='same-view-pair';
       return tool==='describe_scene'&&input.operation==='whole-frame';
     });
     const match=available.find(item=>item.kind==='learned'&&item.basis&&item.reason==='matching task');
     if(match)available.unshift(...available.splice(available.indexOf(match),1));
     for(const item of available){
       const strategy=['instinct','learned'].includes(item.kind);
       const kind=strategy?'action':item.kind==='fact'?'fact':'signal';
       if(item.kind==='question'||offered.has(kind))continue;
       if(kind==='signal'){
         const ref=exposure.token(item.id,item.version);
         if(alreadyOffered().has(ref)){
           (diagnostics.skippedPreviouslyOffered??=[]).push(ref);
           continue;
         }
       }
       if(strategy&&item.reason!=='matching task'&&item.relevance<0.5)continue;
       const token=strategy?[item.kind,item.id,item.version,input.event,input.source]:[item.kind,item.id,item.version];
       const key=JSON.stringify(token);
       if(seen.has(key))continue;
       pending.push(key);offered.add(kind);
       if(strategy){
         const {id,kind,version,summary,procedure,completion,stop}=item;
         const request=result.sensoryReceipt?.senseRequestId;
         const paired=input.event==='change'&&/^[a-f0-9]{64}$/.test(request||'')&&capabilities().includes('sense_history');
         output.push({id,kind,version,summary,procedure,completion,stop,...(item.basis?{basis:item.basis}:{}),...(item.routes?{routes:item.routes}:{}),
             ...(pairs&&item.kind==='learned'&&item.routes?.some(r=>r.operation==='same-view-pair')?{sharedInputs:pairs}:{}),
             ...(paired?{checkOtherSources:{tool:'sense_history',args:{kind:'coverage',senseRequestId:request}}}:{}),
             read:{kind:'recall',category:kind,query:id}});
       }else{
         const {kind,id,version,summary,entityId,assertionId,observedAt,reason,sources,suggestedAction}=item;
         output.push({kind,id,version,summary,entityId,observedAt,reason,sources,suggestedAction,
              ...(item.entityIds?.length?{entityIds:item.entityIds}:{}),
              ...(item.uncertainty?{uncertainty:item.uncertainty}:{}),
              ...(item.actions?.length?{actions:item.actions}:{}),
              ...(item.placement?{placement:item.placement}:{}),
              ...(item.subjects?.length?{subjects:item.subjects,feature:item.feature}:{}),
              ...(item.hypothesis?{hypothesis:item.hypothesis}:{}),
              ...(item.earlierObservation?{earlierObservation:item.earlierObservation}:{}),
              ...(assertionId?{read:{kind:'assertion',assertionId}}:{})});
       }
     }
   }
   // One additional opportunity can coexist with a location question.
   // Select an existing optional procedure. Never insert a relationship.
   let precedent;
   if(tool==='ask_decision'&&!failed&&result.status==='model_hypothesis'&&result.persisted&&
      !seen.has('opportunity:relationship')&&!output.some(row=>row.id==='connect-entities'||row.sharedInputs)){
     const measured=array(args.questions).filter(q=>result.answers?.[q.id]&&result.evidenceIds?.[q.id]&&
       ['noul','choice','score'].includes(q.type));
     if(measured.length){
       try{
         const classify=require(resolve(base,'precedents.cjs')).learn(cfg.knowledgeDb,sourcesFor(cameras),run);
         const match=classify(measured);
         diagnostics.considered=measured.length;
         if(match){
           const response=lookup({event:'relationship',automatic:true,category:'instinct'},cameras);
           const method=response.result.find(x=>x.id==='connect-entities');
           if(method){
             const {kind,id,version,summary,procedure,stop}=method;
             output.push({kind,id,version,summary,procedure,stop,
               questionId:match.id,evidenceId:result.evidenceIds[match.id],
               basis:'Similar earlier questions sometimes supported a relationship. This cue gives no evidence for either endpoint.'});
             pending.push('opportunity:relationship');
             precedent=match.precedent;
           }
         }
       }catch{diagnostics.precedentUnavailable=true}
     }
   }
   if(!failed&&tool==='get_knowledge'&&['index','questions','entities'].includes(args.kind)&&
       !args.entityId&&!args.query&&!args.offset&&!args.asof&&!args.knownAt){
     const arrival=orient(cameras);
     if(arrival){
       output.unshift(arrival.item);
       diagnostics.event??='orient';
     }
   }
   let sourceTokens,sourceSetAtOffer;
   // A capability is independent of the wording of the current knowledge
   // query. Offer it once on an authorized current read without affecting
   // the query, its limits, a continuation page or a historical snapshot.
   if(!failed&&tool==='get_knowledge'&&result?.status==='ok'&&args.kind!=='page'&&args.kind!=='motion'&&
      !['offset','asof','knownAt','since','until','afterEvidenceId','decisionThroughId'].some(key=>args[key])){
     try{
       const registered=sourcesFor(cameras).sort();
       const signature=JSON.stringify(registered);
       if(registered.length&&signature!==checkedSourceSet){
         const coverage=require(resolve(base,'unrepresented-inputs.cjs'));
         const notice=coverage.opportunity(cfg.knowledgeDb,registered,capabilities(),
           new Set([...alreadyOffered(),...seen]));
         if(notice){
           sourceSetAtOffer=signature;sourceTokens=notice.sources.map(coverage.token);
           pending.push(...sourceTokens);output.push(notice);
         }else checkedSourceSet=signature;
       }
     }catch{diagnostics.signalStatus='unavailable'}
   }
   // Surface a distinct recording inventory when the current task actually
   // involves sound. Only acknowledge a delivered page. Never open a clip.
   if(!failed&&result&&!['unavailable','error','failed'].includes(result.status)){
     try{
       const choice=require('./recording-options.cjs').options(cfg.state,capabilities(),tool,args,result);
       if(choice){
         const key=exposure.token(choice.id,choice.version);
         if(!seen.has(key)&&!alreadyOffered().has(key)){
           const allowed=sourcesFor(cameras);
           if(choice.sources.every(x=>allowed.includes(x))){
             pending.push(key);output.push(choice);
           }
         }
       }
     }catch{diagnostics.signalStatus='unavailable'}
   }
   // A live notice can appear and expire entirely between two agent
   // actions. Use the same delivery key for its recorded counterpart.
   // No additions to model inputs, historical pages or narrow readings.
   const overview=tool==='get_knowledge'&&result?.status==='ok'&&
      ['inventory','index','entities','questions'].includes(args.kind)&&
      !Object.keys(args).some(k=>!['kind','detail','limit'].includes(k));
   const survey=tool==='ask_decision'&&result?.status==='model_hypothesis'&&
      !args.references&&!args.timeRange&&!args.video&&!args.region&&!args.worldRegion&&
      (args.source||args.images?.length)&&!args.images?.some(i=>i.region||i.at);
   if(!failed&&(overview||survey)&&capabilities().includes('sense_history')&&
      !output.some(x=>['anomaly','opportunity','placement-review'].includes(x.kind))){
     try{
       const scope=cameras.filter(x=>initialCameras.includes(x));
       const signal=require(resolve(base,'motion-recall.cjs')).missed(cfg.state,scope,alreadyOffered());
       if(signal){
         const key=JSON.stringify([signal.kind,signal.id,signal.version]);
         if(!seen.has(key)){
           pending.push(key);output.push(signal);
         }
       }
     }catch{diagnostics.signalStatus='unavailable'}
   }
   if(overview&&!failed&&capabilities().includes('ask_decision')&&capabilities().includes('sense_reference')&&
       !output.some(x=>['anomaly','opportunity','placement-review'].includes(x.kind))){
     try{
       const scope=cameras.filter(s=>initialCameras.includes(s));
       const lead=require(resolve(base,'region-leads.cjs')).option(cfg,scope,new Set([...alreadyOffered(),...seen]));
       if(lead){pending.push(exposure.token(lead.id,lead.version));output.push(lead)}
     }catch{diagnostics.signalStatus='unavailable'}
   }
   const suggestions=output.map(({kind,id,version})=>({kind,id,version}));
   let stored;
   if(tool==='propose_knowledge'&&!failed&&!result.duplicate&&result.status==='proposed'&&
      result.commitCheck?.status==='matched'&&result.assertionId){
     try{stored=require(resolve(base,'learning-progress.cjs')).outcome(cfg.knowledgeDb,result.assertionId)}
     catch{/* Keep the original verified receipt intact. */}
   }
   const again=!failed&&tool==='get_knowledge'?readLog.preview(args,result):null;
   const associations=output.length||stored||earlier||again?{optional:true,items:output,...(again?{sameEvidence:again}:{}),...(stored?{stored}:{}),...(earlier?{comparison:earlier}:{}),
      note:'Advisory recall. Related records are historical. Follow up only if useful. Use get_knowledge kind recall to search.'}:undefined;
   diagnostics.offered=suggestions.length;
   diagnostics.elapsedMs=Math.round(performance.now()-start);
   function complete({elapsedMs,delivered,blocker,packet,deliveredView}){
      if(delivered){
        for(const key of pending)seen.add(key);
        if(precedent)diagnostics.relationPrompt=true;
        if(sourceTokens)checkedSourceSet=sourceSetAtOffer;
       diagnostics.comparisons=output.filter(x=>x.earlierObservation).length;
        diagnostics.cues=suggestions.filter(x=>['opportunity','anomaly','placement-review'].includes(x.kind)&&/^[a-f0-9]{64}$/.test(x.id)).map(x=>x.id+':'+x.version);
        if(sourceTokens)diagnostics.cues.push(...sourceTokens);
        if(previous)for(const key of diagnostics.cues)previous.add(key);
      }
      if(typeof memory?.record!=='function'){diagnostics.procedures='unavailable';return}
      const geometry=args.geometryReceiptId||result.geometryReceiptId||
        (tool==='spatial_query'?result.receiptId:undefined);
      const sourceIds=tool==='best_position_object'&&args.decisionEvidenceIds?.length?array(args.decisionEvidenceIds):
        tool==='pin_spatial_thing'?array(args.decisionEvidenceIds):
        tool==='spatial_query'?[args.decisionEvidenceId,...array(args.decisionEvidenceIds)]:
        tool==='propose_knowledge'?array(args.evidenceIds):
        [result.evidenceId,...Object.values(result.evidenceIds||{})];
      const entityIds=unique([result.entityId,result.entity?.entityId,args.entityId,args.entity,args.relationTarget])
        .filter(id=>/^(?:entity|pin):[a-f0-9]{64}$/.test(id));
      const receipt=result.sensoryReceipt||result;
      if(!blocker&&['unavailable','failed','unresolved'].includes(result.status)){
        blocker=typeof result.code==='string'&&/^[a-zA-Z0-9_-]{1,72}$/.test(result.code)?result.code:
          (args.references?'reference-unavailable':'result-unavailable');
      }
      const page=tool==='sense_history'&&packet&&result.status==='ok'?(packet.pages===1?(deliveredView||result):JSON.parse(packet.text)):null;
      const reading=tool==='get_knowledge'&&packet&&result.status==='ok'?
        (packet.pages===1?recovered.visible(args.kind||'decision',deliveredView||result):
         recovered.fragment(args.kind||'decision',JSON.parse(packet.text))):undefined;
      readLog.accept(reading);
      const event={
        ...(tool==='get_knowledge'&&packet?{readEvidenceIds:[]}:{}),...reading,...pointers?.selected(args),...(page?pointers?.offered(page,args.exampleArtifactId):{}),
        schema:1,eventId:randomUUID(),at:new Date().toISOString(),agent,run,model,
        version:clock(),libraryRevision,toolRevision,tool,operation:tool==='best_position_object'?(args.decisionEvidenceIds?.length||args.geometryId?'retained':result.persisted===true?'fresh':'unconfirmed'):args.operation||args.kind||args.catalog?.method||input?.operation||(tool==='get_knowledge'?'decision':undefined),
        status:failed?'failed':typeof result.status==='string'?result.status:'ok',
        opportunities:unique([input?.event,delivered&&precedent?'relationship':null]),
        opportunityId:delivered?precedent:undefined,suggestions:delivered?suggestions:[],
        entityIds,evidenceIds:ids(sourceIds),geometryReceiptId:geometry,geometryType:result.geometryType,
        revisionId:result.revisionId,revises:args.revises,duplicate:result.duplicate,
        assertionId:result.assertionId,correctsAssertionId:args.correctsAssertionId,
        withdrawnAssertionId:args.withdrawal?.assertionId,mapTransformSha256:result.mapTransformSha256||result.map?.mapTransformSha256,
        commitStatus:result.commitCheck?.status,elapsedMs,blocker,
        repeatedInput:!!context?.inputUseOnThisClient?.alreadyReturnedOnClient,source:input?.source,
        senseRequestId:receipt.senseRequestId,artifactIds:ids([...array(receipt.artifactIds),...array(args.artifactLinks).map(x=>x.artifactId),
          args.geometryId,args.artifactId,...array(args.references).map(x=>x.artifactId||x.geometryId)]),
        observedAt:result.frame?.observedAt||result.commitCheck?.observedThrough||receipt.observedAt,
        recallIds:tool==='get_knowledge'&&args.kind==='recall'?
          array(result.result).map(({kind,id,version})=>({kind,id,version})):undefined};
      try{diagnostics.procedures=memory.record({directory,event}).status}
      catch{diagnostics.procedures='failed'}
      if(diagnostics.procedures==='recorded'&&['propose_knowledge','pin_spatial_thing'].includes(tool)&&!failed&&
         (event.commitStatus==='matched'||event.withdrawnAssertionId||event.correctsAssertionId)){
        // The public event and knowledge write have both finished. A failure
        // here never changes the result or retries the original action.
        try{diagnostics.consolidation=memory.consolidate({directory,knowledgeDb:cfg.knowledgeDb}).status}
        catch{diagnostics.consolidation='unavailable'}
      }
   }
   return {associations,diagnostics,complete};
 }
 // Page reads have already passed the same source checks as the initial page.
 function recordPage(part,elapsedMs){
   if(!memory?.record||!pointers)return;
   const page=JSON.parse(part.text);
   const history=part.expandedTool==='sense_history'||(page.originalTool==='sense_history'&&page.delivery==='paged');
   const offered=history?pointers.offered(page):recovered.fragment(part.readKind,page)||{};
   if(!Object.keys(offered).length)return;
   readLog.accept(offered);
   return memory.record({directory,event:{
     schema:1,eventId:randomUUID(),at:new Date().toISOString(),agent,run,model,
     version:clock(),libraryRevision,toolRevision,tool:'get_knowledge',operation:'page',
     status:'ok',elapsedMs,...offered
   }}).status;
 }
 function orient(cameras){
   if(offeredAmbient)return;
   const allowed=sourcesFor(cameras);
   const caps=capabilities();
   const current=exposure.filter(signals(cfg,allowed,caps),alreadyOffered()).result;
   const revision=JSON.stringify([allowed,current.map(s=>[s.id,s.revision,s.status])]);
   if(revision===inspectedRevision)return;
   const notice=require('./orienting.cjs').orient({directory,agent,run,signals:current,
     knowledgeDb:cfg.knowledgeDb,sources:allowed,capabilities:caps,recall});
   inspectedRevision=revision;
   if(notice){
     offeredAmbient=true;
     seen.add(JSON.stringify([notice.item.kind,notice.item.id,notice.item.version]));
   }
   return notice;
 }
 if(channel)hosts.set(channel,orient);
 function historyView(args,view,pages,sources){
   return require(resolve(base,'history-view.cjs')).project(args,view,pages,sources);
 }
 return {explicit,prepare,manage,registerLocations,recordPage,historyView,skillsAvailable:typeof memory?.manage==='function'};
}
function registerRecall(def,z){
 def.description+=' Kind recall retrieves associated facts, opportunities, instincts and learned skills. Use category region to browse and search earlier mask proposals, including labels without a recorded follow-up. Use category observation for words in prior questions and their actual answers and named filings. Category anomaly also finds outstanding coherence reviews with their original kind. Choose category candidate to inspect unadopted procedures supported by actual uses. Use query for your goal. Optionally filter by entityId, evidenceId, source or category.';
 def.schema.kind=z.enum([...def.schema.kind.unwrap().options,'recall']).optional();
 def.schema.category=z.enum(['fact','question','instinct','learned','candidate','observation','region','anomaly','opportunity','placement-review']).optional()
   .describe('Only for kind recall. Leave out for related knowledge and possible actions together.');
}
function management(z){
 const phrase=z.string().trim().min(1);
 return {name:'manage_skill',description:'Review, save or revise a reusable learned strategy. World observations belong in propose_knowledge. Check candidates and actual outcomes before adopting, revising, retiring or restoring a method. Supply id and expectedVersion for changes. Use get_knowledge kind recall to search.',
  schema:{operation:z.enum(['save','edit','retire','restore','read','history','candidates','outcomes','evaluate']),
   id:phrase.optional(),candidateId:phrase.optional(),version:z.number().int().positive().optional(),
   expectedVersion:z.number().int().positive().optional(),reason:phrase.optional(),
   strategy:z.object({goal:phrase,cues:z.array(phrase),capabilities:z.array(phrase),procedure:z.array(phrase).min(1),
     routes:z.array(z.object({from:phrase,operation:phrase,via:phrase}).strict()).min(1).optional()
        .describe('Alternative tool paths. Each connects one source operation to its consumer. Capabilities lists the common prerequisites.'),
     completion:phrase,stop:phrase,resumeWhen:phrase}).strict().optional(),
   evidenceIds:z.array(z.string().regex(/^[a-f0-9]{64}$/)).optional(),offset:z.number().int().nonnegative().optional(),
   limit:z.number().int().positive().optional(),asof:z.string().datetime({offset:true}).optional(),
   knownAt:z.string().datetime({offset:true}).optional()}};
}
module.exports={create,registerRecall,management,orient:(channel,cameras)=>hosts.get(channel)?.(cameras)};
