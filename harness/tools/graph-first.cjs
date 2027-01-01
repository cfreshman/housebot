
'use strict';
// Current semantic map projection; operates on the existing scoped tool results.
// No duplicate storage or history text. Caller's existing authorize/invoke functions remain authoritative.
const byteSize=x=>Buffer.byteLength(JSON.stringify(x));
const point=x=>Array.isArray(x)&&x.length===3&&x.every(Number.isFinite);
const id=x=>typeof x==='string'&&x.length>0;
// Copy only canonical temporal/provenance fields; these are not new state estimates.
function temporalFields(row,observation){
 const range=observation?.observedRange,forecast=observation?.forecast;
 const citationRefs=Array.isArray(row.evidence)?row.evidence.map(e=>e?.id).filter(id):undefined;
 return {...(range?{observedRange:{startAt:range.startAt??null,endAt:range.endAt??null}}:{}),
  ...(forecast?{forecast:{kind:forecast.kind,estimatedDurationSeconds:forecast.estimatedDurationSeconds??null,expectedExpiryAt:forecast.expectedExpiryAt??null,durationBasis:forecast.durationBasis??null}}:{}),
  ...(observation?.observationState!==undefined?{observationState:observation.observationState}:{}),
  ...(observation?.verificationStatus!==undefined?{verificationStatus:observation.verificationStatus}:{}),
  ...(row.currentWorldPresence!==undefined?{currentWorldPresence:row.currentWorldPresence}:{}),
  ...(row.time?{time:row.time}:{}),
  ...(citationRefs?.length?{citationRefs}:{})};
}
function latestEdges(relations,pins){
 const out=new Map();
 for(const x of pins?.recordedRelations||[]){
   if(!id(x.subject)||!id(x.target)||!id(x.predicate))continue;
   out.set(JSON.stringify([x.subject,x.predicate,x.target,x.scope]),{
      from:x.subject,predicate:x.predicate,to:x.target,scope:x.scope,ref:x.assertionId,
      status:x.status,observedAt:x.observedThrough,...((x.observedFrom||x.observedThrough)?{observedRange:{startAt:x.observedFrom??null,endAt:x.observedThrough??null}}:{})});
 }
 for(const x of relations?.result||[]){
   const r=x.relation||x;
   if(x.isLatestRevision===false||!id(r.subjectEntity)||!id(r.targetEntity)||!id(r.predicate))continue;
   out.set(JSON.stringify([r.subjectEntity,r.predicate,r.targetEntity,x.scope]),{
      from:r.subjectEntity,predicate:r.predicate,to:r.targetEntity,scope:x.scope,ref:x.assertionId,
      status:x.status,observedAt:x.latestObservedAt??r.observedRange?.endAt,...temporalFields(x,r)});
 }
 return [...out.values()];
}
function project({inventory,pins,relations,entities}){
 if(inventory?.status!=='ok'||pins?.status!=='ok'||relations?.status!=='ok'||entities?.status!=='ok')
  return {status:'partial',reason:'One or more canonical graph sections unavailable',available:{
    inventory:inventory?.status==='ok',pins:pins?.status==='ok',relations:relations?.status==='ok',entities:entities?.status==='ok'}};
 const nodes=new Map();
 for(const r of [...(inventory.result||[]),...(entities?.result||[])]){
   const k=r.entityId??r.entityRef;
   if(!id(k)||!id(r.name))continue;
   nodes.set(k,{id:k,name:r.name,type:r.entityType??'physical',
     priority:r.importanceRated===false?undefined:r.importance,properties:{},propertiesLoaded:false,
     ...(r.entityType===undefined||r.entityType==='physical'?{location:{state:'undetermined'}}:{}),
     placement:typeof r.placement==='string'?r.placement:r.placement?.category??'unknown'});
 }
 for(const r of pins.pins||[]){
   const k=r.id??r.entityId;
   if(!id(k))continue;
   const n=nodes.get(k)||{id:k,name:r.label??r.name,type:'physical'};
   // A compatible search sphere or reverse crossing is not a located object.
   const positions=(r.active||[]).map(x=>{
     const unresolved=['projected-search-sphere','historical-scan-surface-point'].includes(x.kind)||x.meaning==='search area'||x.meaning==='reverse crossing';
     const compatible=x.mapCompatible===true&&point(x.centerXYZ);
     return {ref:x.revisionId,basis:x.kind,status:x.status,mapCompatible:x.mapCompatible===true,
       ...(compatible?{point:x.centerXYZ,radius:x.radius,uncertaintyKind:x.radiusKind}:{}),
       ...(unresolved?{unresolved:true}:{}),observedAt:x.observedAt};
   });
   n.positions=positions;
   n.placement=positions.length===1&&positions[0].mapCompatible&&!positions[0].unresolved&&point(positions[0].point)
     ?'located-estimate':positions.length?'unresolved':'unknown';
   n.presence='unknown';
   if(n.type==='physical')n.location=n.placement==='located-estimate'?{state:'approximate',point:positions[0].point,radius:positions[0].radius,basis:positions[0].basis,revision:positions[0].ref}: {state:'undetermined'};
   n.properties=n.properties||{};
   n.propertiesLoaded=n.propertiesLoaded||false;
   nodes.set(k,n);
 }
 return {status:'ok',mapFrame:pins.mapTransformSha256,inventoryRevision:inventory.revision,
   nodes:[...nodes.values()],edges:latestEdges(relations,pins),
   pagination:{inventory:inventory.nextPage??null,pins:pins.nextPage??null,relations:relations.nextPage??(relations.hasMore?{kind:'relations',offset:(relations.offset??0)+(relations.result||[]).length}:null),entities:entities?.nextPage??null},
   note:'Current stored graph, not a live presence census. Node placement is an estimate when present; unplaced or unresolved requires another useful observation.'};
}
function data(x){
 if(x?.isError)throw Error('canonical tool failure');
 if(x?.content){const t=x.content.find(y=>y.type==='text')?.text;if(!t)throw Error('canonical response unavailable');return JSON.parse(t);}
 return x;
}
const normalize=s=>s?.trim().replace(/\s+/g,' ').toLowerCase();
const words=s=>normalize(s)?.match(/[\p{L}\p{N}]+/gu)||[];
// Match for retrieval only; no entity creation, merge, rename or identity claim.
function matchRank(node,query){
 const norm=normalize(query),name=normalize(node.name);
 if(node.id===query)return 0;
 if(name===norm)return 1;
 if(name?.includes(norm))return 2;
 const q=words(norm),n=new Set(words(name));
 return q.length>0&&q.every(word=>n.has(word))?3:Infinity;
}
function matches(graph,query){
 return graph.nodes.filter(n=>Number.isFinite(matchRank(n,query))).sort((a,b)=>matchRank(a,query)-matchRank(b,query));
}
function brief(graph,{limit=12,offset=0,query='',full=false}={}){
 if(graph.status!=='ok')return graph;
 const norm=normalize(query);
 let relevant;
 if(norm){
  relevant=matches(graph,query);
 }else{
  const rank=n=>typeof n.priority==='number'?n.priority:-1;
  const ranked=[...graph.nodes].sort((a,b)=>rank(b)-rank(a));
  const open=ranked.filter(n=>n.placement!=='located-estimate');
  const placed=ranked.filter(n=>n.placement==='located-estimate');
  relevant=[];
  for(let i=0;i<Math.max(open.length,placed.length);i++){
   if(open[i])relevant.push(open[i]);
   if(placed[i])relevant.push(placed[i]);
  }
 }
 const picked=full?relevant:relevant.slice(offset,offset+limit);
 const selected=new Set(picked.map(n=>n.id));
 const edges=graph.edges.filter(e=>selected.has(e.from)||selected.has(e.to));
 const more=!full&&offset+picked.length<relevant.length;
 return {...graph,nodes:full?picked:picked.map(({positions,...n})=>({...n,...(positions&&n.location?.state!=='approximate'?{positionCandidates:positions.length}:{})})),
   edges:full?edges:edges.slice(0,limit),matchingEdges:edges.length,totalNodes:graph.nodes.length,
   matchedNodes:relevant.length,shownNodes:picked.length,more,nextOffset:more?offset+picked.length:null,
   lookup:'Query a name or ID. Continue with offset=nextOffset or request full=true for all matching nodes and adjoining edges.'};
}
// Drain each canonical reader within its authorized scope. Preserve its snapshot
// tokens, including for the two readers that supply an offset without nextPage.
async function collect(call,name,input){
 const field=name==='query_spatial_pins'?'pins':'result';
 let args=input,merged;
 for(;;){
  const page=data(await call(name,args));
  if(page?.status!=='ok')return page;
  if(!merged)merged={...page,[field]:[],...(field==='pins'?{recordedRelations:[]}:{})};
  for(const key of ['revision','mapTransformSha256','asof','knownAt','evaluatedAt']){
   if(merged[key]!=null&&page[key]!=null&&merged[key]!==page[key])throw Error('Graph changed while paging '+(input.kind||field));
  }
  const rows=page[field]||[];
  merged[field].push(...rows);
  if(field==='pins')merged.recordedRelations.push(...(page.recordedRelations||[]));
  if(!page.hasMore&&!page.nextPage)return {...merged,hasMore:false,nextPage:null,nextOffset:null};
  const start=args.offset??0;
  const offset=page.nextPage?.offset??page.nextOffset??start+rows.length;
  if(!rows.length||!Number.isSafeInteger(offset)||offset!==start+rows.length||page.offset!=null&&page.offset!==start)
    throw Error('Invalid graph page for '+(input.kind||field));
  args={...input,...page.nextPage,offset};
  if(input.kind!=='inventory'){
   if(page.knownAt)args.knownAt=page.knownAt;
   if(page.asof||page.evaluatedAt)args.asof=page.asof??page.evaluatedAt;
  }
 }
}
async function snapshot(call){
 const limit=48;
 const read=input=>collect(call,'get_knowledge',{detail:'brief',limit,...input});
 const inventory=await read({kind:'inventory'});
 const pins=await collect(call,'query_spatial_pins',{operation:'list',limit,detail:'brief'});
 const relations=await read({kind:'relations'});
 const entities=await read({kind:'entities',entityType:'nonphysical'});
 return project({inventory,pins,relations,entities});
}
// Share only unfinished reads within one client and the same authorized source set.
// Each subscriber may abort independently; when all leave, cancel the shared read.
// Completed snapshots are never cached, and per-query mutation always gets its own copy.
function createInFlightSnapshots(){
 const pending=new Map();
 return async (key,load,signal)=>{
  signal?.throwIfAborted();
  let entry=pending.get(key);
  if(!entry){
   const controller=new AbortController();
   entry={controller,users:0,settled:false};pending.set(key,entry);
   const own=entry;
   entry.promise=Promise.resolve().then(()=>load(controller.signal)).finally(()=>{
    own.settled=true;if(pending.get(key)===own)pending.delete(key);
   });
  }
  entry.users++;
  let onAbort;
  try{
   if(!signal)return await entry.promise;
   const abort=new Promise((_,reject)=>{onAbort=()=>reject(signal.reason);signal.addEventListener('abort',onAbort,{once:true});if(signal.aborted)onAbort();});
   return await Promise.race([entry.promise,abort]);
  }finally{
   if(onAbort)signal.removeEventListener('abort',onAbort);
   if(--entry.users===0&&!entry.settled){if(pending.get(key)===entry)pending.delete(key);entry.controller.abort();}
  }
 };
}
function latestProperties(detail){
 const latest=new Map();
 for(const a of detail?.result||[]){
  if(a.semantics==='named-spatial-pin'||a.semantics==='entity-relation-hypothesis'||a.status==='withdrawn'||a.revisionState==='superseded'||a.revisionState==='corrected')continue;
  const key=a.predicate+'|'+(a.scope||'');
  const old=latest.get(key);
  if(!old||String(a.recorded_at)>String(old.recorded_at))latest.set(key,a);
 }
 return Object.fromEntries([...latest.values()].map(a=>[a.predicate+(a.scope&&a.scope!=='general'?' ('+a.scope+')':''),{value:a.value,status:a.status,ref:a.id,...temporalFields(a,a.observation)}]));
}
async function current(call,options={},base){
 const limit=48;
 const read=input=>collect(call,'get_knowledge',{detail:'brief',limit,...input});
 const graph=base===undefined?await snapshot(call):structuredClone(base);
 if(graph.status==='ok'&&options.query?.trim()){
  const candidates=matches(graph,options.query);
  const byId=candidates.filter(n=>matchRank(n,options.query)===0);
  const exact=candidates.filter(n=>matchRank(n,options.query)===1);
  const resolved=byId.length===1?byId[0]:exact.length===1?exact[0]:candidates.length===1?candidates[0]:null;
  if(resolved){
   const item=resolved;
   const detail=await read({kind:'entity',entity:item.id});
   if(detail?.status==='ok'){
    item.propertiesLoaded=true;
    item.properties=latestProperties(detail);
   }
  }
 }
 return brief(graph,options);
}
function acceptedArgs(measurement){
 // Existing best-position tool owns the estimate and arguments. Never derive XYZ or invent receipt IDs.
 const a=measurement?.best?.pin?.args;
 if(!a||typeof a!=='object'||Array.isArray(a))return null;
 return JSON.parse(JSON.stringify(a));
}
async function locate(call,target){return data(await call('best_position_object',target));}
async function placeAccepted(call,measurement,accept){
 if(accept!==true)return {status:'not-requested'};
 const args=acceptedArgs(measurement);
 if(!args)return {status:'unresolved'};
 const result=data(await call('pin_spatial_thing',args));
 return {status:result?.status==='pinned'&&result?.commitCheck?.status==='matched'&&(!args.entityId||args.entityId===result.entityId)?'matched':'unconfirmed',
   entityId:result?.entityId,revisionId:result?.revisionId,receipt:result};
}
async function updateEdge(call,record){
 // Explicit subject, predicate, object. Existing writer confirms the exact new record.
 const args={entity:record.from,predicate:record.predicate,relationTarget:record.to,
   evidenceIds:record.evidenceIds,...(record.scope?{scope:record.scope}:{}),...(record.value===undefined?{}:{value:record.value})};
 const result=data(await call('propose_knowledge',args));
 return {status:result?.status==='proposed'&&result?.commitCheck?.status==='matched'?'matched':'unconfirmed',assertionId:result?.assertionId,receipt:result};
}
module.exports={byteSize,project,brief,current,snapshot,createInFlightSnapshots,latestProperties,locate,acceptedArgs,placeAccepted,updateEdge};
