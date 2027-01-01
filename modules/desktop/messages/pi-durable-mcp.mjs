// Full first-party TH MCP and local development binding for Pi Durable.
// Tool names, schemas and execution stay on the existing authenticated paths.
import {createRequire} from 'node:module';
import {createHash,randomUUID} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {searchToolCatalog} from '../control/tool-discovery.mjs';
import {validPiProvider} from './pi-local-provider.mjs';
const require=createRequire(import.meta.url);
const uuid=id=>typeof id==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(id);
import {directThTool,thModelToolName,formatToolIndex} from './pi-tool-index.mjs';
import {piProjectMemory} from './pi-project-memory.mjs';
import {archivePiBehavior} from './pi-behavior-ledger.mjs';

export async function openExistingThMcp(profile,{signal,automationRun}={}){
 if(!uuid(profile?.id)||!validPiProvider(profile))throw Error('Configured Pi identity required.');
 const use=require('../control/bridge-deps.cjs');
 const {Client}=use('@modelcontextprotocol/sdk/client/index.js');
 const {StdioClientTransport}=use('@modelcontextprotocol/sdk/client/stdio.js');
 const transport=new StdioClientTransport({command:process.execPath,args:[fileURLToPath(new URL('../mcp.cjs',import.meta.url))],cwd:fileURLToPath(new URL('..',import.meta.url)),
   env:{...process.env,CODEX_THREAD_ID:'',TURTLE_HARES_AGENT_ID:profile.id,TURTLE_HARES_AUTOMATION_RUN_ID:automationRun||'',TURTLE_HARES_DECISION_BACKEND:profile.decisionBackend||'local'},stderr:'pipe'});
 const client=new Client({name:'turtle-hares-pi-durable',version:'1.0.0'});
 try{signal?.throwIfAborted();await client.connect(transport,{signal,timeout:60000});signal?.throwIfAborted();return client}
 catch(error){await client.close().catch(()=>{});throw error}
}

// No annotation allowlist: every operation exposed by the existing MCP server
// is discovered. The server and bridge remain responsible for authorization.
export async function listScopedThTools(client,{signal}={}){
 const items=new Map();let cursor,pages=0;
 do{
   signal?.throwIfAborted();
   if(++pages>10)throw Error('Unexpected TH catalog pagination.');
   const page=await client.listTools(cursor?{cursor}:{},{signal,timeout:30000});
   for(const item of page.tools||[]){
     if(items.has(item.name)||typeof item.description!=='string'||item.inputSchema?.type!=='object')throw Error('Invalid TH tool definition.');
     const access=item._meta?.['turtle-hares/paired-scope']||{version:1,scope:'paired',effect:item.annotations?.readOnlyHint!==true};
     items.set(item.name,{name:item.name,description:item.description,inputSchema:structuredClone(item.inputSchema),readOnly:item.annotations?.readOnlyHint===true,access:structuredClone(access)});
   }
   cursor=page.nextCursor;
 }while(cursor);
 return [...items.values()];
}

// Station preview is projected from the actual typed invocation, never from the private journal.
// Only explicit semantic selectors, enum values and bounded numbers are displayed.
export function publicToolArgumentPreview(name,args){
 if(!args||typeof args!=='object'||Array.isArray(args))return null;
 const own=k=>Object.hasOwn(args,k),preview={};let omitted=false;
 const label=v=>typeof v==='string'&&v.length<=48&&/^[a-zA-Z][a-zA-Z0-9 ._'-]*$/.test(v)&&!/(?:password|secret|token|credential|authorization|bearer|api[ _-]?key|sk-|gh[pousr]_|github_pat_|[0-9a-f]{16})/i.test(v)?v:undefined;
 const number=v=>Number.isFinite(v)&&Math.abs(v)<=1e7?v:undefined;
 const bool=v=>typeof v==='boolean'?v:undefined;
 const en=values=>v=>values.includes(v)?v:undefined;
 const field=(key,fn)=>{if(!own(key))return;const value=fn(args[key]);if(value===undefined)omitted=true;else preview[key]=value;};
 const known=new Set(['get_housebot_prompt','sense_capabilities','sense_reference','sense_segment','sense_graph','sense_history','trigraph_state','get_knowledge','trigraph_update','trigraph_define','ask_decision','tool_search']);
 if(!known.has(name))return null;
 const paging=()=>{field('offset',number);field('limit',number);};
 if(name==='get_housebot_prompt')field('full',bool);
 if(name==='sense_reference'){field('format',en(['original','overlay','crop','map','structured']));paging();}
 if(name==='sense_segment'){field('method',en(['instances','libreyolo-instances','box-regions']));field('source',label);}
 if(name==='sense_graph'||name==='sense_history'){paging();field('source',label);field('frameSet',en(['sampled','native']));}
 if(name==='trigraph_state'||name==='get_knowledge'){field('kind',en(['page','inventory','relation-path','room-place-evidence','registration-graph-evidence']));field('query',label);field('full',bool);paging();}
 if(name==='trigraph_update'||name==='trigraph_define'){field('entity',label);field('predicate',label);field('relationTarget',label);field('entityType',en(['physical','nonphysical']));field('relationTargetType',en(['physical','nonphysical']));field('expectedDurationSeconds',number);}
 if(name==='ask_decision'){
  field('source',label);field('questions',v=>{
   if(!Array.isArray(v))return undefined;
   const items=v.slice(0,3).map(q=>{const a={};if(['noul','choice','score','box','temporal_grounding'].includes(q?.type))a.type=q.type;if(Number.isSafeInteger(q?.imageIndex)&&q.imageIndex>=0)a.imageIndex=q.imageIndex;return a;});
   if(v.length>3||v.some(q=>Object.keys(q||{}).some(k=>!['type','imageIndex'].includes(k))))omitted=true;
   return items;
  });
 }
 if(name==='tool_search')field('limit',number);
 if(Object.keys(args).some(k=>!Object.hasOwn(preview,k)))omitted=true;
 if(omitted)preview['…']='omitted';
 while(JSON.stringify(preview).length>160){const key=Object.keys(preview).filter(k=>k!=='…').at(-1);if(!key)return null;delete preview[key];preview['…']='omitted';}
 return JSON.stringify(preview);
}
function stationCall(name,args){return {callId:randomUUID(),argumentPreview:publicToolArgumentPreview(name,args)};}

export async function createScopedDurableMcp({sdk,pi,client,profile,owner,isCurrent,currentJobs,authorizeJob,search=searchToolCatalog,signal,observe,automationRun,authorizeAutomation,selectClient,freshContext=false,markStartupPhase=()=>{}}){
 if(!uuid(profile?.id)||!validPiProvider(profile)||!owner?.device||typeof isCurrent!=='function'||typeof currentJobs!=='function'||typeof authorizeJob!=='function'||!sdk?.createRegistry||!sdk.defineTool||!sdk.defineExtension)throw Error('Existing paired identity and authorization required.');
 const check=()=>{if(!isCurrent())throw Error('Pairing changed.')};check();
 const note=(name,state,ok,progress,call)=>{try{observe?.({stationTool:{name,state,...(typeof ok==='boolean'?{ok}:{}),...(call||{})},...(progress===undefined?{}:{publicProgress:progress})})}catch{}};
 markStartupPhase('mcp-catalog');const catalog=await listScopedThTools(client,{signal});check();
 const preferredDirect=new Set(Array.isArray(profile.directTools)?profile.directTools:[]);
 async function authorized(args){
   check();
   if(!args||typeof args!=='object'||Array.isArray(args)||Object.hasOwn(args,'caller')||Object.hasOwn(args,'actor')||Object.hasOwn(args,'automationRun'))throw Error('Invalid agent tool arguments.');
   if(automationRun){if(!uuid(automationRun)||typeof authorizeAutomation!=='function'||await authorizeAutomation(automationRun)!==true)throw Error('Scheduled run is no longer authorized.');check();return}
   for(const job of await currentJobs()||[]){
     if(uuid(job?.id)&&job.phone?.device===owner.device&&job.desktop?.worker?.kind==='pi'&&job.desktop.worker.threadId===profile.id&&job.desktop.worker.model===profile.model&&await authorizeJob(job)===true){check();return}
   }
   throw Error('No current paired assignment authorizes that tool call.');
 }
 const projectMemory=piProjectMemory({
   authorize:()=>authorized({}),
   async loadCore(){
     if(!catalog.some(def=>def.name==='memory_core'))throw Error('Core memory tool unavailable.');
     const result=await client.callTool({name:'memory_core',arguments:{}},undefined,{signal,timeout:10000});
     if(result.isError)throw Error('Core memory unavailable.');
     const value=result.structuredContent??JSON.parse(result.content?.find(item=>item.type==='text')?.text||'{}');
     return value.items;
   }
 });
 let sections=projectMemory.sections.filter(section=>!freshContext||section.key!=='core_memory');
 const scheduledSensing=!!automationRun&&profile.scheduledContext==='housebot';
 if(scheduledSensing){
   // Resolve before binding. Durable can retain an old section when render fails.
   await authorized({});
   markStartupPhase('housebot-core-request');const response=await client.callTool({name:'memory_core',arguments:{}},undefined,{signal,timeout:10000});
   await authorized({});
   markStartupPhase('housebot-core-verify');const current=response.structuredContent??JSON.parse(response.content?.find(x=>x.type==='text')?.text||'{}');
   const source=current.items?.find(x=>x.name==='housebot-definition'&&x.layer==='core');
   if(response.isError||current.scheduledContext!=='housebot'||!source?.note||
      createHash('sha256').update(source.note).digest('hex')!==current.version)
      throw Error('Scheduled Housebot definition unavailable.');
   // Reuse section keys so the next shared wake replaces both desktop sections.
   // Neither the session identity nor its ordinary compaction policy changes.
   const clock=current.items.find(x=>x.name==='housebot-wake'&&x.layer==='core');
   sections=[{key:'project_rules',render:()=>source.note},{key:'core_memory',render:()=>[source.source,clock?.note].filter(Boolean).join('\n')}];
 }
 markStartupPhase('mcp-registry');const tools=catalog.map(def=>{markStartupPhase('mcp-register:'+def.name);return sdk.defineTool({
   name:thModelToolName(def.name),description:def.description,parameters:def.inputSchema,...((directThTool(def.name)||preferredDirect.has(def.name))?{}:{deferred:true}),callers:['model'],replay:'unsafe',
   async execute(args,api,context){
     context.abortSignal?.throwIfAborted();await authorized(args);
     const call=stationCall(def.name,args);note(def.name,'running',undefined,undefined,call);let result;const archiveStart=Date.now();
     try{const selected=selectClient?await selectClient(def.name,args):client;if(!selected)throw Error('No current tool route.');result=await selected.callTool({name:def.name,arguments:args},undefined,{signal:context.abortSignal,timeout:1800000});note(def.name,'complete',result.isError!==true,def.name==='phone_activity'&&!result.isError?args.summary:undefined,call);archivePiBehavior(profile,automationRun,{kind:'tool-call',tool:def.name,arguments:args,result,ok:result.isError!==true,startedAt:new Date(archiveStart).toISOString(),elapsedMs:Date.now()-archiveStart})}catch(error){note(def.name,'complete',false,undefined,call);archivePiBehavior(profile,automationRun,{kind:'tool-call',tool:def.name,arguments:args,ok:false,errorType:error?.name,startedAt:new Date(archiveStart).toISOString(),elapsedMs:Date.now()-archiveStart});throw error}
     check();context.abortSignal?.throwIfAborted();
     if(!result.isError&&['memory_put','memory_forget'].includes(def.name))projectMemory.refreshCore();
     if(def.name==='read_local_task')result=projectMemory.omitDuplicateCore(result);
     const output=(result.content||[]).map(item=>item.type==='text'?{type:'text',text:item.text}:
       item.type==='image'&&['image/jpeg','image/png','image/webp','image/gif'].includes(item.mimeType)?{type:'image',mimeType:item.mimeType,data:item.data}:
       item.type==='audio'?{type:'text',text:JSON.stringify({audioMimeType:item.mimeType,bytes:Math.floor((item.data?.length||0)*3/4),note:'Audio artifact returned by the existing tool; use its delivery operation or saved artifact path.'})}:{type:'text',text:'Unsupported MCP output omitted.'});
     if(!output.length&&result.structuredContent!==undefined)output.push({type:'text',text:JSON.stringify(result.structuredContent)});
     return {output,isError:result.isError===true};
   }
 })});
 // These are Pi's actual local tools in Durable's configured workspace, not
 // shell wrappers or phone-invoked remote execution.
 const nativeTools=!scheduledSensing&&pi?.createCodingTools?[
   ...await pi.createCodingTools(profile.workspace),
   pi.createGrepTool(profile.workspace),pi.createFindTool(profile.workspace),pi.createLsTool(profile.workspace),
 ]:[]
 const development=nativeTools.map(tool=>sdk.defineTool({
   name:tool.name,description:tool.description,parameters:tool.parameters,callers:['model'],replay:'unsafe',
   async execute(args,api,context){
     context.abortSignal?.throwIfAborted();await authorized(args);
     const call=stationCall(tool.name,args);note(tool.name,'running',undefined,undefined,call);let result;const archiveStart=Date.now();
     try{result=await tool.execute(randomUUID(),args,context.abortSignal);note(tool.name,'complete',result.isError!==true,undefined,call);archivePiBehavior(profile,automationRun,{kind:'tool-call',tool:tool.name,arguments:args,result,ok:result.isError!==true,startedAt:new Date(archiveStart).toISOString(),elapsedMs:Date.now()-archiveStart})}catch(error){note(tool.name,'complete',false,undefined,call);archivePiBehavior(profile,automationRun,{kind:'tool-call',tool:tool.name,arguments:args,ok:false,errorType:error?.name,startedAt:new Date(archiveStart).toISOString(),elapsedMs:Date.now()-archiveStart});throw error}
     check();context.abortSignal?.throwIfAborted();
     return {output:result.content,details:result.details,isError:result.isError===true};
   }
 }));
 const toolSearch=sdk.defineTool({name:'tool_search',description:'Semantic capability search of existing Turtle Hares tools. Load the best result; search an exact name to retrieve another.',
   parameters:{type:'object',properties:{query:{type:'string',minLength:1,maxLength:500},limit:{type:'integer',minimum:1,maximum:20}},required:['query'],additionalProperties:false},callers:['model'],replay:'unsafe',
   async execute({query,limit=8},api,context){
     await authorized({});
     const deferred=(await api.agent(context)).deferred;
     const allowed=new Set(deferred.map(t=>t.name));
     const docs=catalog.map(d=>({...d,name:thModelToolName(d.name)})).filter(d=>allowed.has(d.name));
     const call=stationCall('tool_search',{query,limit});note('tool_search','running',undefined,undefined,call);let found;const archiveStart=Date.now();
     try{found=await search(docs,{query,limit},{signal:context.abortSignal});note('tool_search','complete',true,undefined,call);archivePiBehavior(profile,automationRun,{kind:'tool-call',tool:'tool_search',arguments:{query,limit},result:found,ok:true,startedAt:new Date(archiveStart).toISOString(),elapsedMs:Date.now()-archiveStart})}catch(error){note('tool_search','complete',false,undefined,call);archivePiBehavior(profile,automationRun,{kind:'tool-call',tool:'tool_search',arguments:{query,limit},ok:false,errorType:error?.name,startedAt:new Date(archiveStart).toISOString(),elapsedMs:Date.now()-archiveStart});throw error}check();
     const top=docs.find(d=>d.name===found.definition?.name);
     const matches=(found.matches||[]).filter(m=>docs.some(d=>d.name===m.name)).map(m=>({name:m.name,description:m.description,score:m.score,readOnly:m.readOnly}));
     return {output:[{type:'text',text:JSON.stringify({mode:found.mode,matches,...(top?{definition:top}:{})})}],details:{loaded:top?[top.name]:[]},...(top?{control:{addTools:[top.name]}}:{})};
   }
 });
 markStartupPhase('mcp-create-registry');const registry=sdk.createRegistry();
 if(!scheduledSensing)registry.install(sdk.defineExtension({name:'turtle-hares-development',tools:development}));
 markStartupPhase('mcp-install-shared');registry.install(sdk.defineExtension({name:'turtle-hares-shared',tools:[...tools,toolSearch],sections:[...sections,{key:'tool_index',render:({agent})=>formatToolIndex([...agent.tools,...agent.deferred])}]}));
 const scope=catalog.map(d=>d.name);
 const verifiedExistingPipeline=scheduledSensing
   ? development.length===0&&scope.includes('get_housebot_prompt')&&(scope.includes('get_knowledge')||['trigraph_state','trigraph_define','trigraph_update'].every(name=>scope.includes(name)))
      &&!scope.includes('workspace_table')&&[...preferredDirect].every(name=>scope.includes(name))
   : development.length>=7&&catalog.length>0;
 if(scheduledSensing&&!verifiedExistingPipeline){const missing=[...preferredDirect].filter(name=>!scope.includes(name));markStartupPhase('mcp-verify:'+JSON.stringify({missing,graph:scope.filter(name=>name.startsWith('trigraph_')||name==='get_knowledge'),housebotPrompt:scope.includes('get_housebot_prompt'),workspace:scope.includes('workspace_table'),development:development.length}));}return {registry,scope,development:development.map(d=>d.name),verifiedExistingPipeline};
}
