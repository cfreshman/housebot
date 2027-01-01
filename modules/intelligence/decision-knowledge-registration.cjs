/* Shared ordinary agent tools, same existing authenticated housebot_sense
 * authority for owner, native Pi, registered Codex worker and scheduled run.
 * No model-supplied caller, endpoint or file path.
 */
// Only a server-resolved, already-authorized bookmark reaches this helper.
// No new selector is accepted from the agent, and no new capture/inference occurs.
async function reopenExactBookmark({route,z,adapter,cfg,decisionBackend,actorContext,sources,authorize,signal,stillAuthorized,workspace}){
 if(route?.tool!=='get_knowledge')return;
 const q=route.args||{};
 // Exact immutable decision evidence is verified. Do not expand entity/assertion
 // history exposure: the legacy readers do not provide equivalent source scope.
 if(q.kind!=='decision'||typeof q.evidenceId!=='string'||!/^[a-f0-9]{64}$/.test(q.evidenceId))return;
 if(Object.keys(q).some(k=>!['kind','evidenceId','since','until'].includes(k)))return;
 const selected=q.kind==='decision'&&decisionBackend!=='local'?cfg.backends?.[decisionBackend]:null;
 if(q.kind==='decision'&&decisionBackend!=='local'&&!selected)return;
 const scoped={...cfg,...(selected||{}),authorizedSources:sources,actorContext};
 const result=await adapter.queryKnowledge(z,q,scoped,{signal});
 if(result?.status!=='ok')return;
 const checked=await authorize(signal);
 if(!stillAuthorized(checked))return;
 const allowed=workspace.grant({...cfg,authorizedSources:checked}),prior=workspace.grant({...cfg,authorizedSources:sources});
 const used=new Set(workspace.receiptSources(result));
 // Native decision records have their own exact observation frames. The cloud
 // receipt store's older read path does not perform a sensor filter itself.
 if(q.kind==='decision'){
   if(!Array.isArray(result.observations)||!result.observations.length)return;
   for(const obs of result.observations){
     const f=obs.frame||{},views=Array.isArray(f.views)&&f.views.length?f.views:[f];
     const names=[...views.map(v=>v.source),...(f.sources||[]),f.audioCoverage?.source].filter(v=>typeof v==='string'&&v);
     if(!names.length)return;for(const name of names)used.add(name);
   }
 }
 if([...used].some(x=>!allowed.includes(x)||!prior.includes(x)))return;
 return {result,sources:[...used].filter(x=>sources.includes(x))};
}
function registerDecisionKnowledge({mcp,catalogDefinitions,z,connect,address,automationScope,ownerCli,automationRun,readConfig,adapter,rolePages}){
 const caller=ownerCli?undefined:process.env.CODEX_THREAD_ID||process.env.TURTLE_HARES_AGENT_ID||undefined
 let cfg;try{cfg=readConfig()}catch{return false}
 if(!cfg?.enabled)return false
 const decisionBackend=process.env.TURTLE_HARES_DECISION_BACKEND||'local'
 const housebot=require('./scheduled-housebot.cjs')
 const scheduledSensing=!!automationRun&&housebot.role(caller,automationRun)
 const trigraphFirst=scheduledSensing&&cfg.trigraphFirst===true
 const outcomes=scheduledSensing?require('./wake-outcome.cjs'):null
 const pages=scheduledSensing?(rolePages||require('./scheduled-pages.cjs').createPages()):null
 if(scheduledSensing){pages?.enableRecovery?.();pages?.attachReadingLinks?.(cfg,caller)}
 async function authorize(signal,definitionOnly=false){
  const key=await connect()
  async function bridge(body){
   const r=await fetch(address+'bridge',{method:'POST',redirect:'error',headers:{'Content-Type':'application/json','X-Orbit-Key':key},
    body:JSON.stringify({...body,...automationScope,...(ownerCli?{ownerCli:true}:{caller})}),signal})
   const data=await r.json()
   if(!r.ok)throw Error('Active paired Housebot context unavailable.')
   return data
  }
  if(automationRun){
   const active=await bridge({op:'automation_context'})
   if(active.active!==true||active.id!==automationRun||active.agent!=='pi/'+caller)throw Error('Scheduled agent context no longer active.')
   // Reading the owner's local instructions does not require sensor discovery.
   if(definitionOnly)return []
  }
  const known=await bridge({op:'housebot_sense',name:'sense_capabilities',input:{}})
  if(!Array.isArray(known.sources))throw Error('Paired sensing context unavailable.')
  return known.sources.map(s=>s.name)
 }
 const graph=require('./graph-first.cjs'),graphPath=require('./graph-path.cjs'),roomPlace=require('./room-place-evidence.cjs'),registrationGraph=require('./registration-graph-evidence.cjs'),sharedSnapshot=graph.createInFlightSnapshots();
 const graphContext=sources=>({...cfg,authorizedSources:sources,actorContext:{agent:ownerCli?'owner-cli':caller??null,run:automationRun??null,kind:ownerCli?'owner-cli':automationRun?'scheduled':'paired'}});
 const graphDispatch=(scoped,name,input,signal)=>name==='query_spatial_pins'?require('./spatial-pin-tool.cjs').queryPins(z,input,scoped,{signal}):input.kind==='inventory'?require(require('node:path').resolve(require('node:path').dirname(cfg.knowledgeDb),'../cognition/inventory.cjs')).read(cfg.knowledgeDb,input):adapter.queryKnowledge(z,input,scoped,{signal});
 async function relationPath(args,sources,extra){
   const scoped=graphContext(sources);
   const base=await sharedSnapshot(JSON.stringify([...new Set(sources)].sort()),signal=>graph.snapshot((name,input)=>graphDispatch(scoped,name,input,signal)),extra.signal);
   const result=await graphPath.query(base,args.path,cfg,extra.signal);
   const checked=await authorize(extra.signal);if(sources.some(x=>!checked.includes(x)))throw Error('Paired sensor scope changed.');
   return result;
 }
 const tools=[[adapter.definition(z),false,adapter.queryDecision],[adapter.knowledgeDefinition(z),true,adapter.queryKnowledge]]
 let cognition=null;
 if(!scheduledSensing&&cfg.knowledgeDb){
   // Paired readers can follow the same explicit lookup links. No automatic
   // suggestions, procedure mutations or scheduled traces on this path.
   require('./cognitive-host.cjs').registerRecall(tools[1][0],z);
 }else if(scheduledSensing&&!trigraphFirst){
   try{
    const service=require('./cognitive-host.cjs');
    const active=service.create({cfg,agent:caller,run:automationRun,catalogDefinitions,channel:rolePages});
    service.registerRecall(tools[1][0],z);
    if(active.skillsAvailable&&cfg.knowledgeProposalsEnabled)tools.push([service.management(z),false,(_z,input)=>active.manage(input)]);
    cognition=active;
   }catch{/* Ordinary authorized tools remain available during a partial installation. */}
 }
 const prompt=require('./housebot-prompt-tool.cjs');tools.push([prompt.definition(z),true,prompt.query]);
 if(trigraphFirst){
  const stateDefinition={description:'Read current Housebot world model: named nodes, compatible map placements, and directed relationships. Query by name or ID. Follow nextOffset for more matches or use full for all matching nodes with edges. Supply path.from and path.to as exact names or IDs for a directed relationship evidence chain (not a physical route). Supply roomPlace for the existing native scan geometry topology and preview transform, not semantic identity or navigability. Supply registrationGraph for exact current accepted camera transform and native diagnostic comparison, not a replacement pose.',inputSchema:{path:graphPath.schema(z).optional(),roomPlace:roomPlace.schema(z).optional(),registrationGraph:registrationGraph.schema(z).optional(),offset:z.number().int().nonnegative().optional(),limit:z.number().int().min(1).max(48).optional(),query:z.string().max(120).optional(),full:z.boolean().optional()},annotations:{readOnlyHint:true,destructiveHint:false,openWorldHint:false},_meta:{'turtle-hares/paired-scope':{version:1,scope:'paired',effect:false}}};
  const readGraph=async(args,extra)=>{
   const graphTrace=outcomes?.start('trigraph_state',args);
   let stage='authorization-before';
   try{
   const sources=await authorize(extra.signal);
   if(args.registrationGraph||args.kind==='registration-graph-evidence'){const result=await registrationEvidence(args,sources,extra);outcomes?.complete('trigraph_state',result,null,false,result,graphTrace);return {content:[{type:'text',text:JSON.stringify(result)}]};}
   if(args.roomPlace||args.kind==='room-place-evidence'){const result=await roomPlaceEvidence(args,sources,extra);outcomes?.complete('trigraph_state',result,null,false,result,graphTrace);return {content:[{type:'text',text:JSON.stringify(result)}]};}
   if(args.path||args.kind==='relation-path'){const result=await relationPath(args,sources,extra);outcomes?.complete('trigraph_state',result,null,false,result,graphTrace);return {content:[{type:'text',text:JSON.stringify(result)}]};}
   const scoped=graphContext(sources);
   const dispatch=(name,input,signal)=>name==='query_spatial_pins'?require('./spatial-pin-tool.cjs').queryPins(z,input,scoped,{signal}):input.kind==='inventory'?require(require('node:path').resolve(require('node:path').dirname(cfg.knowledgeDb),'../cognition/inventory.cjs')).read(cfg.knowledgeDb,input):adapter.queryKnowledge(z,input,scoped,{signal});
   const sameScope=JSON.stringify([...new Set(sources)].sort());
   stage='base';
   const base=await sharedSnapshot(sameScope,signal=>{
    let phase='base';
    return graph.snapshot((name,input)=>{phase=name==='query_spatial_pins'?'pins':input.kind;return dispatch(name,input,signal)}).catch(error=>{if(error&&typeof error==='object')error.graphStage=phase;throw error;});
   },extra.signal);
   const result=await graph.current((name,input)=>{stage=name==='query_spatial_pins'?'pins':input.kind;return dispatch(name,input,extra.signal)},args,base);
   stage='authorization-after'; const checked=await authorize(extra.signal);
   if(sources.some(x=>!checked.includes(x)))throw Error('Paired sensor scope changed.');
   outcomes?.complete('trigraph_state',result,null,false,result,graphTrace);
   return {content:[{type:'text',text:JSON.stringify(result)}]};
   }catch(e){const reason=e?.reason||(e?.killed?'deadline':e?.code)||e?.name||'failed'; const safe=/^[A-Za-z0-9_-]{1,60}$/.test(reason)?reason:'failed'; outcomes?.complete('trigraph_state',null,null,true,null,graphTrace,null,'graph-'+(e?.graphStage||stage)+'-'+safe);throw e;}
  };
  // The installed native Durable binding checks for get_knowledge at startup.
  // The graph view is canonical; exact page tokens recover already-delivered tool evidence,
  // not another knowledge model or a new observation. Preserve the existing scope checks.
  mcp.registerTool('trigraph_state',stateDefinition,readGraph);
  catalogDefinitions.push({name:'trigraph_state',description:stateDefinition.description,inputSchema:stateDefinition.inputSchema,readOnly:true});
  const pageDefinition={...stateDefinition,description:'Compatibility alias of trigraph_state; use kind=page and the exact pageToken for earlier evidence, or kind=relation-path with exact path.from and path.to for a directed relationship evidence chain; kind=room-place-evidence reads existing native scan topology; kind=registration-graph-evidence reads current camera native registration diagnostics.',inputSchema:{...stateDefinition.inputSchema,kind:z.enum(['page','relation-path','room-place-evidence','registration-graph-evidence']).optional(),pageToken:z.string().min(1).optional()}};
  const readPageOrGraph=async(args,extra)=>{
   if(args.kind!=='page')return readGraph(args,extra);
   if(!args.pageToken)return {isError:true,content:[{type:'text',text:'Use the exact pageToken supplied by the existing tool result.'}]};
   const trace=outcomes?.start('get_knowledge',args);
   try{
    const sources=await authorize(extra.signal),part=pages?.read(args.pageToken,sources);
    const allowed=await authorize(extra.signal);
    if(!part||!pages.read(args.pageToken,allowed)){
     const scope=sources.filter(x=>allowed.includes(x));
     const why=pages?.inspect?.(args.pageToken,scope);
     const bookmark=pages?.readingScope?.(args.pageToken,scope);
     const route=bookmark?.action;
     if(route?.tool==='get_knowledge'&&route.args?.kind==='decision'){
       try{
         const revived=await reopenExactBookmark({route,z,adapter,cfg,decisionBackend,actorContext:graphContext(scope).actorContext,sources:scope,authorize,signal:extra.signal,workspace:require('./sensory-tools.cjs'),
           stillAuthorized:checked=>!!pages.readingScope(args.pageToken,scope.filter(x=>checked.includes(x)))});
         if(revived){
           const view={status:'ok',recovery:{kind:'authorized-bookmark-read',note:'Reopened the original stored evidence selector; not the old rendered page or a new observation.'},result:revived.result};
           const packet=pages.deliver('get_knowledge',JSON.stringify(view),[...new Set([...bookmark.required,...revived.sources])],undefined,route);
           outcomes?.delivery(packet,true);outcomes?.complete('get_knowledge',{status:'ok',continuation:true},null,false,packet.text,trace,packet);
           return {content:[{type:'text',text:packet.text}]};
         }
       }catch{extra.signal?.throwIfAborted();}
     }
     outcomes?.complete('get_knowledge',null,null,true,null,trace,null,route&&(route.tool!=='get_knowledge'||route.args?.kind!=='decision')?'page-expired-with-link':why==='missing'?'page-cache-miss':why==='scope-unavailable'?'page-scope-unavailable':'page-unavailable');
     if(route&&(route.tool!=='get_knowledge'||route.args?.kind!=='decision'))return {isError:true,content:[{type:'text',text:JSON.stringify({status:'page-expired',reopen:route,note:'The prior client closed. Reopen the original authorized result; no new observation occurred.'})}]};
     return {isError:true,content:[{type:'text',text:'Page unavailable in the current client. Use the exact current run pageToken or pageRecovery.reopen when supplied. This failure says nothing about the evidence.'}]};
    }
    outcomes?.delivery(part,true);
    outcomes?.complete('get_knowledge',{status:'ok',continuation:true},null,false,part.text,trace,part);
    return {content:[{type:'text',text:part.text}]};
   }catch(e){outcomes?.complete('get_knowledge',null,null,true,null,trace,null,'page-read-failed');throw e;}
  };
  mcp.registerTool('get_knowledge',pageDefinition,readPageOrGraph);
  catalogDefinitions.push({name:'get_knowledge',description:pageDefinition.description,inputSchema:pageDefinition.inputSchema,readOnly:true});
 }
 if(cfg.knowledgeDb&&require('node:fs').existsSync(require('node:path').resolve(require('node:path').dirname(cfg.knowledgeDb),'../cognition/entity-priorities.cjs'))){
   const priorities=require('./priority-tool.cjs');tools.push([priorities.definition(z,cfg),false,priorities.query]);
 }
 if(cfg.knowledgeProposalsEnabled)tools.push([adapter.proposalDefinition(z),false,adapter.queryProposal],[adapter.entityDefinition(z),false,adapter.queryEntity])
 if(cfg.spatialQueryScript){const spatial=require('./spatial-tool.cjs');tools.push([spatial.definition(z),true,spatial.query]);}
 if(cfg.spatialPinScript){const pins=require('./spatial-pin-tool.cjs');tools.push([pins.pinDefinition(z),false,pins.queryPin],[pins.queryDefinition(z),true,pins.queryPins]);}
 if(cfg.describeSceneScript){const describe=require('./describe-scene-tool.cjs');tools.push([describe.definition(z),false,describe.query],[describe.audioDefinition(z),false,describe.queryAudio]);}
 if(scheduledSensing&&!trigraphFirst&&cfg.knowledgeDb){const feedback=require('./agent-feedback.cjs');tools.push([feedback.definition(z),false,feedback.query]);}
 const workspace=require('./sensory-tools.cjs')
 const compare=scheduledSensing&&cfg.spatialQueryScript?require('./box-recall.cjs'):null
 const comparisons=compare?.create()
 const memoryTrail=scheduledSensing&&!trigraphFirst&&cfg.knowledgeDb?
   require(require('node:path').resolve(require('node:path').dirname(cfg.knowledgeDb),'../cognition/episode-recall.cjs')).create():null
 workspace.attach(tools,z,cfg)
 if(scheduledSensing){
   const descriptor=tools.find(t=>t[0].name==='sense_reference')?.[0];
   if(descriptor)descriptor.schema.detail=z.enum(['brief','full']).optional().describe('Recorded still judgments default to brief. Full or fullRead includes all response fields.');
 }
 const revisit=require('./revisit-read.cjs');
 if(cfg.knowledgeDb)revisit.register(tools.find(t=>t[0].name==='get_knowledge')[0],z);
 async function roomPlaceEvidence(args,sources,extra){
   const result=await roomPlace.query(cfg,args,extra.signal);
   const checked=await authorize(extra.signal);if(sources.some(x=>!checked.includes(x)))throw Error('Paired sensor scope changed.');
   return result;
 }
 async function registrationEvidence(args,sources,extra){
   const result=await registrationGraph.query(cfg,args,sources,extra.signal);
   const checked=await authorize(extra.signal);if(sources.some(x=>!checked.includes(x)))throw Error('Paired sensor scope changed.');
   return result;
 }
 const protocol=cfg.provider==='systemone-native'&&cfg.evidenceDb?require('./measurement-protocol.cjs'):null;
 if(cfg.knowledgeDb){
   const kd=tools.find(t=>t[0].name==='get_knowledge')[0];
   kd.description+=' For an existing named subject the shorter entityRef works in entityId, entity and relationTarget fields. Kind inventory shows the physical register with active pin status, name and entityId. Filter with query or entityId. A placement filter uses the same map compatibility and paging as kind entities, restricted to physical subjects. Use offset and limit to page.';
   kd.schema.kind=z.enum([...kd.schema.kind.unwrap().options,'inventory','motion','room-place-evidence','registration-graph-evidence']).optional();kd.schema.roomPlace=roomPlace.schema(z).optional();kd.schema.registrationGraph=registrationGraph.schema(z).optional();kd.description+=' Kind registration-graph-evidence reads exact current accepted camera frame and native factor candidate, held-out comparison and conditional covariance. Use registrationGraph.source for an authorized camera. No pose replacement.';kd.description+=' Kind room-place-evidence reads existing candidate native rooms/places and exact geometry edges; use roomPlace.layer, nativeId, edgeOffset and edgeLimit. These are not canonical entity identities or metric routes.';
   if(cfg.spatialPinScript){kd.schema.kind=z.enum([...kd.schema.kind.unwrap().options,'relation-path']).optional();kd.schema.path=graphPath.schema(z).optional();kd.description+=' Kind relation-path with path.from and path.to exact existing node names or IDs returns a directed evidence chain, not a physical route.';}
   kd.description+=' Kind motion lists recorded camera motion signals, including ones that expired between calls. Use source, since, until, asof, knownAt and nextPage. The interval describes observations, not an activity label.';
 }
 const discovery=protocol?require('./discovery-query.cjs'):null;
 if(protocol){
   const locator=require('./best-position-object.cjs');
   if(locator.available(cfg))tools.push([locator.definition(z),false,locator.query]);
   const decision=tools.find(t=>t[0].name==='ask_decision')[0];
   protocol.expose(z,decision);
   discovery.expose(z,decision);
 }
 const measuredPositions=scheduledSensing?require('./position-comparison.cjs').create():null;
 const unfinished=scheduledSensing&&!trigraphFirst&&cfg.knowledgeDb&&tools.some(t=>t[0].name==='best_position_object')
   ?require('./position-resume.cjs').create(cfg,caller):null;
 if(unfinished){
   const kd=tools.find(t=>t[0].name==='get_knowledge')[0];
   kd.schema.kind=z.enum([...kd.schema.kind.unwrap().options,'position-estimates']).optional();
   kd.description+=' Kind position-estimates reopens unfinished position checks. Filter by entityId for a previously linked subject, evidenceId for an exact measurement, source for its target camera, or query for words in the original subject or name. These filters never assign an identity. Use nextPage unchanged.';
 }
 const priorLocation=scheduledSensing&&!trigraphFirst&&tools.some(t=>t[0].name==='best_position_object')&&cfg.knowledgeDb
   ?require('./prior-location.cjs').create(cfg,caller):null;
 const joint=scheduledSensing&&cfg.knowledgeProposalsEnabled&&tools.some(t=>t[0].name==='pin_spatial_thing')
   ?require('./claim-and-position.cjs'):null;
 const rereads=scheduledSensing&&!trigraphFirst?require('./repeated-read-page.cjs').create():null;
 let pinOne;
 for(const [def,readOnly,query] of tools){
  const grouped=['pin_spatial_thing','propose_knowledge'].includes(def.name)?require('./proposal-group.cjs'):null;
  const initialRating=scheduledSensing&&grouped&&cfg.knowledgeProposalsEnabled&&tools.some(t=>t[0].name==='entity_priorities')
    ?require('./initial-importance.cjs'):null;
  if(initialRating)initialRating.expose(def,z);
  if(joint&&def.name==='propose_knowledge')joint.expose(z,def);
  if(grouped)grouped.expose(z,def);
  if(rereads&&['get_knowledge','sense_reference'].includes(def.name))
    def.description+=' On an unchanged repeat of an entity read or full judgment-group read, the first page indexes the records. Use get_knowledge with the returned fullRead to expand that exact response.';
  if(trigraphFirst&&def.name==='get_knowledge')continue;
  const graphNames={propose_knowledge:'trigraph_update',define_entity:'trigraph_define'};
  catalogDefinitions.push({name:trigraphFirst?(graphNames[def.name]||def.name):def.name,description:def.description,inputSchema:def.schema,readOnly})
  const invoke=async(args,extra,binding)=>{
   const definitionOnly=def.name==='get_housebot_prompt'
   let trace;
   let stage='authorization'
   try{
    const sources=await authorize(extra.signal,definitionOnly)
    stage='read'
    const readStarted=performance.now()
    trace=outcomes?.start(def.name,args)
    if(def.name==='get_knowledge'&&args.kind==='registration-graph-evidence'){const result=await registrationEvidence(args,sources,extra);outcomes?.complete(def.name,result,null,false,result,trace);return {content:[{type:'text',text:JSON.stringify(result)}]};}
    if(def.name==='get_knowledge'&&args.kind==='room-place-evidence'){const result=await roomPlaceEvidence(args,sources,extra);outcomes?.complete(def.name,result,null,false,result,trace);return {content:[{type:'text',text:JSON.stringify(result)}]};}
    if(def.name==='get_knowledge'&&args.kind==='relation-path'){const result=await relationPath(args,sources,extra);outcomes?.complete(def.name,result,null,false,result,trace);return {content:[{type:'text',text:JSON.stringify(result)}]};}
    const assessment=initialRating?.split(args);
    if(assessment)args=assessment.record;
    if(cfg.knowledgeDb)args=require('./entity-reference.cjs').resolve(def.name,args,cfg.knowledgeDb)
    if(def.name==='get_knowledge'&&args.kind==='inventory'&&args.placement){
      if(args.entityType&&args.entityType!=='physical')throw Object.assign(Error('Inventory is limited to physical subjects.'),{code:'HOUSEBOT_QUERY_ERROR',reason:'wrong-fields'});
      // Preserve the map compatibility rules and continuation of the
      // ordinary entities query. The inventory has no map evaluator.
      args={...args,kind:'entities',entityType:'physical'};
    }
    args=require('./measurement-protocol.cjs').resolveGeometry(def.name,args,cfg)
    if(def.name==='get_knowledge'&&args.kind==='page'){
      const part=pages?.read(args.pageToken,sources)
      const allowed=await authorize(extra.signal)
      if(!part||!pages.read(args.pageToken,allowed)){
        const route=pages?.readingLink?.(args.pageToken,sources.filter(x=>allowed.includes(x)));
        outcomes?.complete(def.name,null,null,true,null,trace,null,route?'page-expired-with-link':'page-unavailable')
        if(route)return {isError:true,content:[{type:'text',text:JSON.stringify({
          status:'page-expired',reopen:route,
          note:'The prior client closed. The old page cannot be read here. For the original record request this ordinary authorized lookup. Metadata can change. No new sample or action occurred.'
        })}]};
        return {isError:true,content:[{type:'text',text:'Page unavailable in the current client. Use this runÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢s exact page token. For an older client use pageRecovery.reopen when supplied, or the original evidence or assertion ID. This failure says nothing about the evidence.'}]}
      }
      if(!part.recoverySlice&&!part.delivery?.seen?.has(part.number)){
        try{cognition?.recordPage?.(part,Math.round(performance.now()-readStarted))}
        catch{outcomes.guidance({error:true})}
      }
      outcomes.delivery(part,true)
      outcomes.complete(def.name,{status:'ok',continuation:true},null,false,part.text,trace,part)
      return {content:[{type:'text',text:part.text}]}
    }
    let comparison,discoveryBatch;
    if(def.name==='ask_decision'){
     if(discovery){
       discoveryBatch=discovery.compile(args);
       if(discoveryBatch)args=discoveryBatch.args;
     }
     if(protocol&&args.questions.some(q=>q.repeatOf)){
       comparison=protocol.bind(args,{...cfg,authorizedSources:sources});
       args=comparison.args;
     }
     const modes=[args.worldRegion!==undefined,args.images!==undefined,args.video!==undefined,args.source!==undefined].filter(Boolean).length;
     if(modes>1||args.region!==undefined&&args.source===undefined)throw Error('Choose one camera input mode: source/region, worldRegion, images, or video.')
     if(args.source!==undefined&&!sources.includes(args.source)||args.images!==undefined&&(!Array.isArray(args.images)||args.images.some(v=>!sources.includes(v.source)))||args.video!==undefined&&!sources.includes(args.video.source))throw Error('Unknown current sensing source.')
    }
    const backendSpecific=def.name==='ask_decision'||def.name==='best_position_object'||def.name==='get_knowledge'&&(!args.kind||args.kind==='decision');
    const selected=backendSpecific&&decisionBackend!=='local'?cfg.backends?.[decisionBackend]:null;
    if(backendSpecific&&decisionBackend!=='local'&&!selected)throw Error('Configured decision backend unavailable.');
    const explicit=def.name==='get_knowledge'&&args.kind==='recall';
    if(explicit&&!cognition)cognition=require('./cognitive-host.cjs').create({cfg,agent:caller,run:automationRun,catalogDefinitions});
    const artifactLookup=def.name==='get_knowledge'&&args.kind==='artifact-links';
    const contextCfg={...cfg,authorizedSources:sources,actorContext:{agent:ownerCli?'owner-cli':caller??null,run:automationRun??null,kind:ownerCli?'owner-cli':automationRun?'scheduled':'paired'}};
    const followup=def.name==='get_knowledge'&&args.kind==='followups';
    const inventory=def.name==='get_knowledge'&&args.kind==='inventory'&&cfg.knowledgeDb
    const motion=def.name==='get_knowledge'&&args.kind==='motion'&&cfg.knowledgeDb;
    const estimates=unfinished&&def.name==='get_knowledge'&&args.kind==='position-estimates';
    const result=estimates?await require('./position-resume.cjs').read(contextCfg,caller,args,extra.signal):motion?require(require('node:path').resolve(require('node:path').dirname(cfg.knowledgeDb),'../cognition/motion-recall.cjs')).lookup(cfg.state,sources,args):inventory?require(require('node:path').resolve(require('node:path').dirname(cfg.knowledgeDb),'../cognition/inventory.cjs')).read(cfg.knowledgeDb,args):followup?revisit.read(contextCfg,args,workspace.grant(contextCfg)):explicit?await require('./recall-placement.cjs').withPlacement(cognition.explicit(args,sources),args,contextCfg,z,extra.signal):artifactLookup?await workspace.call(contextCfg,'artifact-links',args,{signal:extra.signal}):await query(z,args,{...cfg,...(selected||{}),authorizedSources:sources,actorContext:{agent:ownerCli?'owner-cli':caller??null,run:automationRun??null,kind:ownerCli?'owner-cli':automationRun?'scheduled':'paired'}},{signal:extra.signal})
    if(comparison&&result?.evidenceIds){
      try{result.measurementComparison=comparison.compare(result)}
      catch{result.measurementComparison={status:'comparison-unavailable',note:'Keep the new receipt. The comparison could not be checked.'}}
    }
    let positionEstimates;
    if(scheduledSensing&&discoveryBatch&&result?.persisted&&tools.some(t=>t[0].name==='best_position_object')){
      try{
        const rows=discovery.summarize(discoveryBatch.pairs,result,trigraphFirst?'trigraph_update':'propose_knowledge');
        positionEstimates=await require('./best-position-object.cjs').individual(contextCfg,rows,result.catalog,extra.signal);
      }catch{extra.signal?.throwIfAborted()}
    }
    let outstanding;
    if(unfinished&&inventory&&result?.status==='ok'){
      try{outstanding=await unfinished(args,sources,extra.signal)}
      catch{extra.signal?.throwIfAborted();outcomes?.guidance({revisitMiss:true})}
    }
    let earlierLocation;
    if(!outstanding&&priorLocation&&result?.status==='ok'){
      try{earlierLocation=await priorLocation(def.name,args,sources,extra.signal)}
      catch{extra.signal?.throwIfAborted()}
    }
    const elapsedMs=Math.round(performance.now()-readStarted)
    stage='recheck'
    const recheckedSources=await authorize(extra.signal,definitionOnly)
    if(binding)binding.authorized=true;
    // Membership comes from the same authenticated capabilities call as
    // admission. A pause or stale frame is not a change of source scope.
    let boundSources=[]
    if(estimates||motion){
      boundSources=result.sources||[];
      if(boundSources.some(s=>!sources.includes(s)||!recheckedSources.includes(s)))throw Error('Paired sensor scope changed.');
    }
    if(def.name==='best_position_object'){
      const required=[...new Set([...(args.cameras||[]),...(result?.sources||[])])];
      if(required.some(s=>!sources.includes(s)||!recheckedSources.includes(s)))throw Error('Paired sensor scope changed.');
      boundSources=required;
    }
    if(def.name==='ask_decision'||def.name==='describe_scene'){
      const requested=[args.source,args.video?.source,...(args.sources??[]),
                       ...(args.images??[]).map(v=>v.source)]
      const used=(result?.frame?.views??[]).map(v=>v.source)
      boundSources=[...requested,...used].filter(source=>sources.includes(source))
      if(boundSources.some(source=>!recheckedSources.includes(source)))
        throw Error('Paired sensor scope changed.')
    }
    if(comparison){
      const allowed=workspace.grant({...cfg,authorizedSources:recheckedSources});
      if(comparison.sources.some(s=>!allowed.includes(s)))throw workspace.invalid('The source scope for the original question changed.','reference-source-scope-changed');
      boundSources=[...new Set([...boundSources,...comparison.sources.filter(s=>sources.includes(s))])];
    }
    const fromWorkspace=def.name==='sense_history'||def.name==='sense_change'||def.name==='sense_timeline'||def.name==='sense_segment'||def.name==='sense_reference'||args.references||artifactLookup||followup||(def.name==='get_knowledge'&&args.kind==='recordings')||result?.sensoryReceipt;
    const incoming=[...new Set([...(fromWorkspace?workspace.receiptSources(result):workspace.linkSources(result)),
      ...(Array.isArray(result?.judgmentSummary?.sources)?result.judgmentSummary.sources:[])])];
    if(result?.companionMeasurements){
      // Derived partners are optional, not part of commit verification.
      const linked=result.companionMeasurements.sources;
      const before=workspace.grant(contextCfg);
      const after=workspace.grant({...cfg,authorizedSources:recheckedSources});
      if(!Array.isArray(linked)||!linked.length||linked.some(s=>!before.includes(s)||!after.includes(s)))
        delete result.companionMeasurements;
      else boundSources=[...new Set([...boundSources,...linked.filter(s=>sources.includes(s))])];
    }
    if(incoming.length){
      const allowed=workspace.grant({...cfg,authorizedSources:recheckedSources});
      const prior=workspace.grant(contextCfg);
      if(incoming.some(s=>!allowed.includes(s)||!prior.includes(s)))throw workspace.invalid('An input source is unavailable or has changed.','reference-source-scope-changed');
      boundSources=[...new Set([...boundSources,...incoming.filter(s=>sources.includes(s))])];
    }
    // A historical forecast is advisory. Losing its source cannot invalidate a committed write.
    if(def.name==='propose_knowledge'||def.name==='get_knowledge'){
      for(const record of [result,...(Array.isArray(result?.result)?result.result:[])]){
        if(!record?.priorExpectation)continue;
        const scope=record.priorExpectation.sources;
        const grants=workspace.grant({...cfg,authorizedSources:recheckedSources});
        const before=workspace.grant(contextCfg);
        if(!Array.isArray(scope)||!scope.every(x=>grants.includes(x)&&before.includes(x))){
          delete record.priorExpectation;
          continue;
        }
        boundSources=[...new Set([...boundSources,...scope.filter(x=>recheckedSources.includes(x))])];
      }
    }
    if(explicit){
      boundSources=[...new Set([...result.result.flatMap(x=>[...(x.sources||[]),...(x.earlierObservation?.sources||[])]),...(result.recordedPlacement?.sources||[])].filter(s=>sources.includes(s)))];
      if(boundSources.some(s=>!recheckedSources.includes(s)))throw Error('Paired sensor scope changed.');
    }
    if(definitionOnly&&automationRun)require('./scheduled-housebot.cjs').record(cfg,caller,automationRun,'get_housebot_prompt',result.status,result.version)
    let view=assessment?.importance!==undefined
      ?await initialRating.finish(z,contextCfg,result,assessment.importance):result;
    if((def.name==='ask_decision'||def.name==='get_knowledge'&&(!args.kind||args.kind==='decision'))&&result){
      view=require('./object-bearing.cjs').view(result)
    }
    if(inventory&&(args.entityId||args.query?.trim())&&result.total>0){
      try{
        cognition??=require('./cognitive-host.cjs').create({cfg,agent:caller,run:automationRun,catalogDefinitions});
        view=cognition.registerLocations(result,sources.filter(s=>recheckedSources.includes(s)));
        const linked=view.result.flatMap(r=>(r.earlierEstimates||[]).flatMap(x=>x.sources||[]));
        boundSources=[...new Set([...boundSources,...linked])];
      }catch{/* A missing optional estimate must not hide a physical name. */}
    }
    if(inventory&&args.query&&result.total===0){
      try{
        const path=require('node:path');
        const leads=require(path.resolve(path.dirname(cfg.knowledgeDb),'../cognition/inventory-leads.cjs'));
        view=leads.extend(result,args,cfg.knowledgeDb,sources.filter(s=>recheckedSources.includes(s)),!!discovery);
        boundSources=[...new Set([...boundSources,...(view.discovery?.leads||[]).map(x=>x.source),...(view.discovery?.measurements||[]).flatMap(x=>x.sources||[]),...(view.discovery?.interpretation?.sources||[])])];
      }catch{/* The register still answers the exact query. */}
    }
    if(discoveryBatch&&result){
      const subjects=discovery.summarize(discoveryBatch.pairs,result,trigraphFirst?'trigraph_update':'propose_knowledge');
      if(subjects)view={located:subjects,...view};
    }
    if(discovery&&def.name==='describe_scene'&&result?.code==='local-vision-admission-unavailable'&&
        !args.timeRange&&!args.worldRegion&&!args.references?.length&&!args.region){
      const cameras=[...(args.sources||[]),args.source].filter(s=>sources.includes(s)&&recheckedSources.includes(s));
      if(cameras.length)view={...view,alternative:{
        tool:'ask_decision',wholeViewSources:[...new Set(cameras)],
        ...(tools.some(t=>t[0].name==='sense_segment')?{discover:{
          tool:'sense_segment',selections:[...new Set(cameras)].map(source=>({source})),
          use:'Choose a view for an independent set of proposed regions. This detector has a limited vocabulary. Use imageArtifactId as an original artifactId in ask_decision references to check several findings on those exact pixels. Separate individual instances before filing. A detector label is not an identity.'
        }}:{}),
        use:'On a whole view you can also ask about things the register may be missing. Send a batch of locate questions, each with an id and subject. uncheckedRegions revisits uncatalogued label candidates from earlier views. surveyOptions revisits existing names. Both are optional. The decision service has its own availability.',
        historical:{kind:'scenes',source:cameras[0],detail:'brief'}
      }};
      if(scheduledSensing&&!trigraphFirst&&cameras.length&&cfg.knowledgeDb){
        try{
          const path=require('node:path');
          if(tools.some(t=>t[0].name==='sense_reference')){
            const gaps=require(path.resolve(path.dirname(cfg.knowledgeDb),'../cognition/region-leads.cjs'));
            const leads=gaps.explore(cfg,sources.filter(s=>recheckedSources.includes(s)),cameras);
            if(leads){
              view.alternative.uncheckedRegions=leads;
              boundSources=[...new Set([...boundSources,...leads.leads.map(x=>x.source)])];
            }
          }
        }catch{/* Detector history is optional. The register remains usable. */}
        try{
          const path=require('node:path');
          const survey=require(path.resolve(path.dirname(cfg.knowledgeDb),'../cognition/survey-options.cjs'));
          const options=[...new Set(cameras)].map(s=>survey.suggest(cfg.knowledgeDb,s,
             sources.filter(c=>recheckedSources.includes(c)),contextCfg.actorContext)).filter(Boolean);
          if(options.length)view.alternative.surveyOptions=options;
        }catch{/* The scene result and ordinary typed route stay available. */}
      }
    }
    if(!followup&&!motion&&!estimates&&result&&(result.sensoryReceipt?.revisitedChanges||def.name==='get_knowledge')){
      try{
        const prior=workspace.grant(contextCfg);
        const allowed=workspace.grant({...cfg,authorizedSources:recheckedSources}).filter(s=>prior.includes(s));
        const measured=revisit.related(cfg,def.name,args,result,allowed);
        if(measured){
          boundSources=[...new Set([...boundSources,...measured.sources.filter(s=>sources.includes(s))])];
          view={...view,linkedRevisits:measured};
          outcomes?.guidance({revisited:measured.items.length});
        }
      }catch{outcomes?.guidance({revisitMiss:true})}
    }
    if(scheduledSensing&&def.name==='define_entity'&&result?.created){
      try{view=require('./catalog-choices.cjs').nameContext({...cfg,authorizedSources:recheckedSources},args,result)}
      catch{outcomes.guidance({catalogError:true})}
    }
    if(def.name==='query_spatial_pins'&&(scheduledSensing||args.detail==='brief')&&pages?.keep){
      try{view=require('./pin-answer.cjs').project(view,args,pages,boundSources)}
      catch{/* Preserve the original spatial answer and its evidence. */}
    }
    if(scheduledSensing&&(def.name==='sense_reference'||def.name==='ask_decision'&&view?.frame?.videoTimeline)){
      try{
        const working=require('./working-view.cjs');
        const interval=def.name==='ask_decision'&&working.changeEvidence(view);
        if(interval)view={...view,...interval};
        const short=working.project(def.name,args,view,pages,boundSources);
        if(short)view=short;
      }catch{/* The original authorized evidence is already available. */}
    }
    if(def.name==='get_knowledge'){
      if(args.detail==='brief'||(scheduledSensing&&args.detail!=='full')){
        view=require('./knowledge-view.cjs').projectKnowledge(view,args)
      }
      if(protocol&&(!args.kind||args.kind==='decision')&&view?.observations?.length){
        try{
          const {resolve,dirname}=require('node:path');
          const memory=resolve(dirname(cfg.knowledgeProposalScript||cfg.knowledgeDb),'../cognition/decision-links.cjs');
          const after=workspace.grant({...cfg,authorizedSources:recheckedSources});
          const authorizedSources=workspace.grant(contextCfg).filter(s=>after.includes(s));
          const links=require(memory).trace({knowledgeDb:cfg.knowledgeDb,observations:view.observations,authorizedSources});
          view={...view,observations:links.observations,filing:{status:links.status,asOf:links.asOf,edges:links.edges,
            note:'citedBy lists active named claims that used this receipt at lookup time. A citation can be context or contrary evidence. Read the claim by assertionId to check the interpretation.'}};
          boundSources=[...new Set([...boundSources,...links.sources.filter(s=>recheckedSources.includes(s))])];
        }catch{view={...view,filing:{status:'unavailable'}}}
      }
      if(protocol&&(!args.kind||args.kind==='decision')&&view?.observations?.some(x=>x.wireQuestionSha256)){
        view={...view,measurementReuse:'To revisit a decision with a recorded wireQuestionSha256, use its id in ask_decision questions as repeatOf alongside a new question id. Select inputs and any state explicitly. The original response is not supplied to the decision model.'};
      }
      if(cfg.knowledgeDb&&['entity','assertion','artifact-links'].includes(view?.kind)){
        try{
          const {resolve,dirname}=require('node:path');
          const area=require(resolve(dirname(cfg.knowledgeDb),'../cognition/area-recall.cjs'));
          const allowed=workspace.grant({...cfg,authorizedSources:recheckedSources});
          const eligible=workspace.grant(contextCfg).filter(s=>allowed.includes(s));
          view=area.project(cfg,view,eligible,catalogDefinitions.map(d=>d.name));
        }catch{outcomes?.guidance({error:true})}
      }
      if(cfg.knowledgeDb&&['inventory','entity'].includes(args.kind)){
        try{
          const path=require('node:path');
          view=require(path.resolve(path.dirname(cfg.knowledgeDb),'../cognition/named-observations.cjs'))
             .attach(args,view,catalogDefinitions.map(t=>t.name));
        }catch{/* A missing optional lookup never discards the original entity. */}
      }
      if(scheduledSensing&&pages?.keep&&(!args.kind||args.kind==='decision')&&args.detail!=='full'&&view?.observations?.length){
        try{
          const allowed=sources.filter(name=>recheckedSources.includes(name));
          const projection=require('./decision-history.cjs').project(view,pages,boundSources,allowed,args);
          if(projection){view=projection.compact;boundSources=projection.sources}
        }catch{/* Preserve the original answer when a compact view cannot be formed. */}
      }
      if(scheduledSensing&&args.kind==='entity'&&args.detail!=='full'){
        try{view=require('./working-view.cjs').subjectOverview(view,args)}
        catch{/* Any unknown record shape falls through to the existing full answer. */}
      }
      if(automationRun)housebot.recordRead(cfg,caller,automationRun,args.kind,view,null,result,args.detail,elapsedMs)
    }
    if(cfg.knowledgeDb){
      try{view=require('./entity-reference.cjs').present(def.name,view,cfg.knowledgeDb)}
      catch{/* A failed optional lookup cannot make the original answer unavailable. */}
    }
    if(def.name==='get_knowledge'&&pages?.keep&&['questions','inventory'].includes(args.kind)&&(scheduledSensing||args.detail==='brief')){
      try{view=require('./catalog-overview.cjs').compact(view,args,pages,boundSources,result)}
      catch{/* Fall through to the unshortened response. */}
    }
    if(scheduledSensing&&result&&typeof result==='object'&&!Array.isArray(result)){
      if(def.name==='best_position_object'||positionEstimates?.size){
        const local=require('./position-neighbors.cjs');
        const allowed=sources.filter(s=>recheckedSources.includes(s));
        const candidates=positionEstimates?[...positionEstimates.values()]:
          [view.best,view.conditionalPosition,view.singleViewEstimate,view.broadEstimate].filter(Boolean);
        if(def.name==='best_position_object')local.attach(contextCfg,view.map,candidates,allowed);
        boundSources=[...new Set([...boundSources,...local.scope(candidates,allowed)])];
      }
      if(def.name==='sense_history'&&args.kind==='visual-changes'&&cognition?.historyView){
        try{view=cognition.historyView(args,view,pages,boundSources)}
        catch{outcomes.guidance({error:true})}
      }
      let repeatedRead;
      if(rereads&&(def.name==='get_knowledge'&&args.kind==='entity'||def.name==='sense_reference'&&args.detail==='full')){
        try{
          repeatedRead=rereads.check(def.name,args,view,pages,boundSources);
          if(repeatedRead?.index)view=repeatedRead.index;
        }catch{/* Preserve the whole response if comparison fails. */}
      }
      const wakeContext=housebot.wakeContext(automationRun,def.name,args,result)
      let advisory;
      if(cognition){
        try{
          advisory=cognition.prepare(def.name,args,result,wakeContext,recheckedSources,false,view?.located,sources);
        }catch{outcomes.guidance({error:true})}
      }else if(!trigraphFirst)outcomes.guidance({error:true});
      const adviceKey=Object.hasOwn(view,'associations')?'guidance':'associations';
      let extraView=advisory?.associations?{[adviceKey]:advisory.associations}:{};
      if(outstanding){
        if(outstanding.sources.every(s=>sources.includes(s)&&recheckedSources.includes(s))){
          extraView.unfinishedPositions=outstanding.item;
          boundSources=[...new Set([...boundSources,...outstanding.sources])];
        }else outstanding=undefined;
      }
      if(earlierLocation){
        if(earlierLocation.item.sources.every(s=>sources.includes(s)&&recheckedSources.includes(s))){
          boundSources=[...new Set([...boundSources,...earlierLocation.item.sources])];
          extraView.otherOpportunity=earlierLocation.item;
        }else{earlierLocation.withheld();earlierLocation=undefined}
      }
      let episode;
      if(memoryTrail&&(result.status==='ok'||def.name==='query_spatial_pins')){
        try{
          const eligible=sources.filter(s=>recheckedSources.includes(s));
          let names;
          if(def.name==='get_knowledge'&&args.kind==='entity'&&result.entity?.hasSpatialPlacement===false){
            let lookup;
            names=target=>{
              lookup??=require('./catalog-choices.cjs').identityIndex(cfg.knowledgeDb,eligible);
              return lookup(target);
            };
          }
          episode=memoryTrail.offer(def.name,args,eligible,pages,result.entity,names,!!(outstanding||earlierLocation));
          if(episode){
            extraView.earlierInThisRun=episode.history;
            boundSources=[...new Set([...boundSources,...episode.sources])];
          }
        }catch{outcomes.guidance({error:true})}
      }
      let positionLink;
      if(measuredPositions&&(def.name==='best_position_object'||positionEstimates)){
        try{
          const pairs=require('./best-position-object.cjs').comparisons(def.name==='best_position_object'?result:null,positionEstimates);
          positionLink=measuredPositions.plan(pairs,sources.filter(s=>recheckedSources.includes(s)));
          boundSources=[...new Set([...boundSources,...positionLink.sources])];
        }catch{outcomes.guidance({error:true})}
      }
      let candidatePair;
      if(comparisons&&def.name==='ask_decision'){
        try{
          candidatePair=comparisons.plan(args,result,view.located,
             recheckedSources.filter(s=>sources.includes(s)));
          if(candidatePair.option){
            extraView.compareRegions=candidatePair.option;
            boundSources=[...new Set([...boundSources,...candidatePair.option.targets.map(t=>t.source)])];
          }
        }catch{outcomes.guidance({error:true})}
      }
      if(compare&&def.name==='spatial_query'&&args.operation==='compare_boxes'){
        const follow=compare.follow(result);
        if(follow)extraView.interpretationOfOverlap=follow;
      }
      // Put the receipt-bound control next to the judgment. The original
      // candidate, source and geometric uncertainty remain together.
      if(result.catalog?.candidates?.length){
        try{
          const selection=require('./catalog-choices.cjs').choices(cfg.knowledgeDb,def.name,args,result,recheckedSources.filter(s=>sources.includes(s)),cfg.evidenceDb);
          if(selection){
            const {catalog,...original}=view;
            view={catalog:selection.catalog,...original};
            outcomes.guidance({catalog:selection.summary});
          }
        }catch{outcomes.guidance({catalogError:true})}
      }
      let text=JSON.stringify({wakeContext,...extraView,...view})
      if(wakeContext.responseOrigin==='media-request'&&
         Buffer.byteLength(text,'utf8')<=require('./scheduled-pages.cjs').LIMIT){
        // Keep single-page observation times and the run's actual counters
        // beside the end of the measurement. Long answers lead with them.
        text=JSON.stringify({...view,...extraView,wakeContext})
      }
      if(advisory?.associations){
        const linked=advisory.associations.items.flatMap(x=>[...(x.sources||[]),...(x.earlierObservation?.sources||[])]);
        boundSources=[...new Set([...boundSources,...linked.filter(s=>recheckedSources.includes(s))])];
      }
      if(def.name==='get_knowledge'&&args.detail==='full'&&(!args.kind||args.kind==='decision')){
        try{
          const grouped=require('./shared-decision-fields.cjs').full(args,view,pages,boundSources);
          if(grouped)text=JSON.stringify({...grouped,...extraView,wakeContext});
        }catch{/* Use the original response when exact reconstruction is unavailable. */}
      }
      if(discoveryBatch&&pages.keep){
        try{
          const brief=discovery.brief(view,catalogDefinitions.map(d=>d.name),cfg.knowledgeDb,args.questions,positionEstimates);
          if(brief){
            const fullRead=pages.keep(def.name,text,boundSources,pages.reopen?.(def.name,args,view));
            const concise=JSON.stringify({...brief,fullRead,...extraView,wakeContext});
            if(Buffer.byteLength(concise)<Buffer.byteLength(text))text=concise;
          }
        }catch{/* The original, scoped result remains deliverable in full. */}
      }
      if(trigraphFirst&&def.name==='ask_decision'&&pages.keep){
        try{
          // Typed evidence summary, not another world state or implicit knowledge write.
          // Exact named comparisons use the same existing scoped canonical property reader.
          let compared=false;
          const compact=await require('./decision-observation-view.cjs').compact({result,questions:args.questions,pairs:discoveryBatch?.pairs,knowledgeDb:cfg.knowledgeDb,positionEstimates,
            readProperty:async(entity,predicate)=>{compared=true;return adapter.queryKnowledge(z,{kind:'entity',entity,predicate,detail:'brief',limit:48},contextCfg,{signal:extra.signal})}});
          if(compact){
            if(compared){const checked=await authorize(extra.signal);if(boundSources.some(s=>!checked.includes(s)))throw Error('Paired sensor scope changed.');}
            const fullRead=pages.keep(def.name,text,boundSources,pages.reopen?.(def.name,args,view));
            const concise=JSON.stringify({...compact,fullRead,...extraView,wakeContext});
            if(Buffer.byteLength(concise)<=require('./scheduled-pages.cjs').LIMIT&&(Buffer.byteLength(concise)<Buffer.byteLength(text)||compact.observations.some(o=>o.currentProperty)))text=concise;
          }
        }catch{extra.signal?.throwIfAborted();/* Keep the existing scoped full reply if the optional projection fails. */}
      }
      if(joint&&binding&&grouped)binding.committed=joint.captured(result);
      if(binding&&def.name==='ask_decision')binding.survey=result;
      if(binding)for(const name of boundSources)binding.required.add(name);
      const packet=pages.deliver(def.name,text,boundSources,def.name==='get_knowledge'?(args.kind||'decision'):undefined,pages.reopen?.(def.name,args,view),exposed)
      if(repeatedRead&&packet.pages===1){
        repeatedRead.commit();
        if(repeatedRead.index)packet.repeatIndexedBytes=repeatedRead.index.repeated.originalBytes;
      }
      if(outstanding&&packet.pages===1){
        outstanding.delivered();
        outcomes.guidance({cues:outstanding.keys});
      }
      if(positionLink&&packet.pages===1)positionLink.delivered();
      if(candidatePair&&packet.pages===1)candidatePair.delivered();
      if(earlierLocation){
        const delivered=packet.pages===1||JSON.parse(packet.text).fields?.some(f=>f.path?.length===1&&f.path[0]==='otherOpportunity'&&f.value?.check?.tool==='best_position_object');
        if(delivered){
          earlierLocation.delivered();
          outcomes.guidance({cues:[earlierLocation.key]});
        }else earlierLocation.withheld();
      }
      try{
        if(episode&&packet.pages===1)episode.delivered();
        memoryTrail?.receive(def.name,args,result,positionEstimates,boundSources);
      }catch{outcomes.guidance({error:true})}
      if(advisory){
        try{
          const delivered=!advisory.associations||packet.pages===1||JSON.parse(packet.text).fields?.some(f=>
            f.path?.length===1&&f.path[0]===adviceKey&&f.value?.optional===true)===true;
          advisory.complete({delivered,elapsedMs,packet,deliveredView:view});
          if(!delivered)advisory.diagnostics.offered=0;
          outcomes.guidance(advisory.diagnostics);
        }catch{outcomes.guidance({error:true})}
      }
      outcomes.delivery(packet)
      outcomes.complete(def.name,result,wakeContext,false,view,trace,packet)
      return {content:[{type:'text',text:packet.text}]}
    }
    if(binding&&def.name==='ask_decision')binding.survey=result;
    if(binding)for(const name of boundSources)binding.required.add(name);
    outcomes?.complete(def.name,result,null,false,view,trace)
    return {content:[{type:'text',text:JSON.stringify(view)}]}
   }catch(error){
    let recovery='';
    if(scheduledSensing&&stage==='read'&&cognition){
      try{
        const failure=cognition.prepare(def.name,args,{},null,[],true);
        const item=failure.associations?.items?.find(x=>x.kind==='instinct');
        if(item)recovery=' Optional recovery guidance. '+item.procedure[0]+' '+item.stop;
        const typed=typeof error?.message==='string'&&/^Decision tool error: ([A-Za-z0-9 _-]{1,80}) \/ ([A-Za-z0-9_-]{1,80})[.:;]/.exec(error.message);
        const blocker=error?.code==='HOUSEBOT_QUERY_ERROR'?error.reason:typed?typed[2]:
          ['HOUSEBOT_PROPOSAL_VALIDATION','HOUSEBOT_REFERENCE_INPUT','HOUSEBOT_PIN_INPUT','HOUSEBOT_SCENE_VALIDATION'].includes(error?.code)?error.code:
          error?.name==='ZodError'?'argument-shape':'request-failed';
        failure.complete({delivered:!!recovery,blocker});
        outcomes.guidance(failure.diagnostics);
      }catch{outcomes.guidance({error:true})}
    }
    if(binding&&stage==='read')binding.authorized=true;
    if(stage!=='authorization')outcomes?.complete(def.name,null,null,true,null,trace,null,error?.reason||error?.code||stage)
    if(scheduledSensing&&stage==='read')housebot.failed(def.name)
    if(def.name==='get_knowledge'){
     const diagnostic=error?.code==='HOUSEBOT_QUERY_ERROR'
     // Record recognized field names only, never their values. Recall and
     // inventory use local readers instead of the legacy query validator.
     const fieldReport=diagnostic&&error.reason==='wrong-fields'&&!error.diagnostics?
       {providedKeys:Object.keys(args).filter(k=>Object.hasOwn(def.schema,k)).sort()}:error?.diagnostics;
     if(automationRun&&stage!=='authorization')require('./scheduled-housebot.cjs').recordRead(cfg,caller,automationRun,args.kind,null,diagnostic?error.reason:stage,undefined,args.detail,undefined,diagnostic?fieldReport:undefined)
     if(diagnostic)return {isError:true,content:[{type:'text',text:error.message+recovery}]}
    }
    if(definitionOnly&&automationRun){
     require('./scheduled-housebot.cjs').record(cfg,caller,automationRun,'get_housebot_prompt','failed-'+stage)
     return {isError:true,content:[{type:'text',text:'Housebot definition unavailable during '+stage+'.'}]}
    }
    if(error?.code==='ENTITY_REFERENCE_ERROR')return {isError:true,content:[{type:'text',text:error.message}]}
    if(error?.code==='ENTITY_PRIORITY_INPUT')return {isError:true,content:[{type:'text',text:error.message}]}
    if(error?.code==='POSITION_INPUT')return {isError:true,content:[{type:'text',text:error.message}]}
    if(error?.code==='HOUSEBOT_DISCOVERY_INPUT')return {isError:true,content:[{type:'text',text:error.message}]}
    if(error?.code==='HOUSEBOT_REFERENCE_INPUT')return {isError:true,content:[{type:'text',text:'Reference unavailable. '+error.message+recovery}]}
    if(error?.code==='HOUSEBOT_PIN_INPUT'&&def.name==='pin_spatial_thing')return {isError:true,content:[{type:'text',text:'Placement unavailable. '+error.message+recovery}]}
    if(error?.code==='HOUSEBOT_PROPOSAL_VALIDATION'&&def.name==='propose_knowledge')return {isError:true,content:[{type:'text',text:'Knowledge proposal rejected. '+error.message+recovery}]};
    if(error?.code==='HOUSEBOT_SCENE_VALIDATION'&&['describe_scene','sense_audio'].includes(def.name))return {isError:true,content:[{type:'text',text:'Invalid scene request: '+error.message+' Correct the request using the tool schema or choose another useful question.'+recovery}]};
    // Only bounded, adapter-generated diagnostic codes, never provider body,
    // paths, arguments, raw media, or arbitrary exception text.
    const m=typeof error?.message==='string'?error.message.match(/^Decision tool error: ([A-Za-z0-9 _-]{1,80}) \/ ([A-Za-z0-9 _-]{1,80})(?:; reviewed historical source [A-Za-z0-9_-]{1,120}, region \[[0-9.,]+\])?(?:; HTTP ([0-9]{3}))?\. This is not a negative observation\.$/):null;
    const text=m?'Decision tool error: '+m[1]+' / '+m[2]+(m[3]?'; HTTP '+m[3]:'')+'. This is not a negative observation.':'Local decision/knowledge evidence unavailable; not a negative observation.';
    return {isError:true,content:[{type:'text',text:text+recovery}]}
   }
  };
  if(joint&&def.name==='pin_spatial_thing')pinOne=invoke;
  const single=joint&&def.name==='propose_knowledge'?joint.bind(invoke,()=>pinOne,authorize,pages):invoke;
  const exposed=trigraphFirst&&def.name==='propose_knowledge'?'trigraph_update':trigraphFirst&&def.name==='define_entity'?'trigraph_define':def.name;
  const description=trigraphFirst&&def.name==='propose_knowledge'?'Update an actual current world-model subject property or directed relationship. Use entity ID, stable predicate, relationTarget for an edge, and exact evidence IDs. Do not write catalogs or prose diaries. Matched commit receipt confirms the operation.':trigraphFirst&&def.name==='define_entity'?'Define or resolve a distinguishable named world-model node (physical/nonphysical). Reuse the same entity ID for positions and directed edges.':def.description;
  mcp.registerTool(exposed,{description,inputSchema:def.schema,annotations:{readOnlyHint:readOnly,destructiveHint:false,openWorldHint:false},_meta:{'turtle-hares/paired-scope':{version:1,scope:'paired',effect:!readOnly}}},grouped?grouped.bind(single,authorize,pages,def.name,exposed):
       def.name==='ask_decision'&&discovery?require('./survey-batches.cjs').bind(invoke,authorize,pages):invoke)
 }
 return true
}
module.exports={registerDecisionKnowledge,reopenExactBookmark}

