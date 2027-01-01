/* Pi Durable bounds a model-facing text result at 50 KiB. Split the final
 * UTF-8 envelope, never the input evidence or the underlying model request.
 * Continuations stay in this one authenticated MCP client and are retryable.
 */
const {randomUUID}=require('node:crypto');
const LIMIT=50*1024;
const length=text=>Buffer.byteLength(text,'utf8');
const size=value=>length(JSON.stringify(value));
function envelope(tool,part,total,token,fields,wholePage){
 if(wholePage)return {delivery:'paged',originalTool:tool,part,parts:total,
   note:'Optional fragment of an earlier page. Stop when the detail is found. wholePage returns that entire page in one call. nextPage only continues this copy.',
   wholePage,nextPage:part<total?{kind:'page',pageToken:token}:null,fields};
 return {delivery:'paged',originalTool:tool,part,parts:total,
   note:'One stored response. Read nextPage with get_knowledge before following any inner history cursor. Paths locate fields in the original JSON. Numeric steps index arrays. No new observation.',
   nextPage:part<total?{kind:'page',pageToken:token}:null,fields};
}

// Split only oversized subtrees. Normal list rows and their evidence travel
// together; a single long string uses explicit contiguous UTF-16 offsets.
function* split(value,path,budget){
 if(size({path,value})<=budget){yield {path,value};return}
 if(value!==null&&typeof value==='object'){
   for(const [key,child] of Object.entries(value)){
     yield* split(child,[...path,Array.isArray(value)?Number(key):key],budget);
   }
   return;
 }
 if(typeof value!=='string')throw Error('path cannot fit');
 let offset=0;
 while(offset<value.length){
   let lo=offset,hi=Math.min(value.length,offset+budget);
   while(lo<hi){
     const mid=Math.ceil((lo+hi)/2);
     if(size({path,offset,text:value.slice(offset,mid)})<=budget)lo=mid;
     else hi=mid-1;
   }
   if(lo<value.length&&/[\uD800-\uDBFF]/.test(value[lo-1])&&/[\uDC00-\uDFFF]/.test(value[lo]))lo--;
   if(lo<=offset)throw Error('path cannot fit');
   yield {path,offset,text:value.slice(offset,lo)};
   offset=lo;
 }
}

function pagesFor(value,budget){
 const pages=[];let fields=[],used=0;
 for(const item of split(value,[],budget)){
   const n=size(item);
   if(n>budget)throw Error('field cannot fit');
   if(used+n+Number(fields.length>0)>budget){pages.push(fields);fields=[];used=0}
   used+=n+Number(fields.length>0);fields.push(item);
 }
 if(fields.length)pages.push(fields);
 return pages;
}

function restore(texts){
 const top=Object.create(null);
 for(const text of texts){
   const {fields}=JSON.parse(text);
   for(const field of fields){
     const path=['root',...field.path];
     let at=top;
     for(let i=0;i<path.length-1;i++){
       const step=path[i];
       if(!Object.hasOwn(at,step))at[step]=typeof path[i+1]==='number'?[]:Object.create(null);
       at=at[step];
     }
     const key=path.at(-1);
     if(Object.hasOwn(field,'offset')){
       const before=Object.hasOwn(at,key)?at[key]:'';
       if(typeof before!=='string'||before.length!==field.offset)throw Error('non-contiguous text');
       at[key]=before+field.text;
     }else{
       if(Object.hasOwn(at,key))throw Error('duplicate path');
       at[key]=field.value;
     }
   }
 }
 return top.root;
}

function encode(tool,text,bound=LIMIT,wholePage){
 const bytes=length(text);
 if(bytes<=bound)return {texts:[text],bytes};
 const id=randomUUID();
 const token=index=>id+'.'+index;
 // A precomputed envelope with the widest possible counters bounds every
 // real page, including the next-page arguments and instruction text.
 const budget=bound-size(envelope(tool,bytes,bytes+1,token(bytes+1),[],wholePage));
 let pages,serialized=false;
 try{pages=pagesFor(JSON.parse(text),budget)}
 catch{
   // Even an unusually long JSON key must be recoverable. The individual
   // page remains valid JSON and explicitly identifies serialized text.
   pages=pagesFor(text,budget-128);
   serialized=true;
 }
 const texts=pages.map((fields,i)=>{
   const packet=envelope(tool,i+1,pages.length,token(i+2),fields,wholePage);
   if(serialized)packet.encoding='concatenate-text-for-original-json';
   return JSON.stringify(packet);
 });
 if(!texts.length||texts.some(t=>length(t)>bound))throw Error('delivery page size');
 const restored=restore(texts);
 if((serialized?restored:JSON.stringify(restored))!==text)throw Error('delivery integrity');
 return {texts,bytes,token};
}

function createPages(firstTiming){
 const cache=new Map();
 let links,graphFirst=false;
 function attachReadingLinks(cfg,agent){
   graphFirst=cfg?.trigraphFirst===true;
   links=require('./reading-links.cjs').create(cfg,agent);
 }
 function readingScope(key,authorized){
   if(cache.has(key)||!links)return;
   try{return links.lookupScoped(key,authorized)}catch{return}
 }
 function readingLink(key,authorized){return readingScope(key,authorized)?.action}
 function savePointers(keys,sources,action){
   if(!links||!action||!keys.length)return;
   try{links.remember(keys,sources,action)}catch{/* Persistence is optional. Live pages always work. */}
 }
 let pending=typeof firstTiming==='function';
 // The model can see a long page live, but its later conversation
 // summarizer retains 2,000 UTF-16 code units from a tool reply. Keep the
 // recovery addresses at the beginning. The 50 KiB transport still applies.
 let enabled=false;
 const small=2000;
 const enableRecovery=()=>{enabled=true};
 function reopen(tool,args,view){
   if(tool==='get_knowledge'&&args?.kind!=='page'){
     const kind=args?.kind||'decision';
     const query={...args,kind};
     if(!['decision','inventory','core','count','activities'].includes(kind)){
       if(view?.asof)query.asof=view.asof;
       if(view?.knownAt)query.knownAt=view.knownAt;
     }
     if(kind==='decision'&&view?.nextPage?.decisionThroughId)query.decisionThroughId=view.nextPage.decisionThroughId;
     if(size(query)<=750)return {tool,args:query};
     const assertionId=view?.result?.[0]?.id;
     if(kind==='entity'&&assertionId)return {tool,args:{kind:'assertion',assertionId}};
   }
   const request=view?.sensoryReceipt?.senseRequestId||view?.senseRequestId;
   if(typeof request==='string'&&/^[0-9a-f]{64}$/.test(request))
      return {tool:'sense_reference',args:{senseRequestId:request}};
   const id=view?.observations?.[0]?.id||Object.values(view?.evidenceIds||{})[0];
   if(typeof id==='string'&&/^[0-9a-f]{64}$/.test(id))
      return {tool:'get_knowledge',args:{kind:'decision',evidenceId:id}};
 }
 // An index belongs to this one already-authorized response. Each link
 // rechecks the original grant. Selecting one item keeps both judgments,
 // its optical witness, uncertainty and the route back to the whole survey.
 function targetDirectory(original,required,again,keys){
   if(original.detail!=='locate'||!Array.isArray(original.results)||original.results.length<2||
      original.results.some(r=>!r.subject||!original.images?.[r.imageIndex]))return;
   const pending=[];
   function entry(value){
     const key=randomUUID()+'.target';
     pending.push([key,value]);
     return {kind:'page',pageToken:key};
   }
   const rows=original.results.map((r,i)=>{
     const image=original.images[r.imageIndex];
     const open=entry({status:original.status,kind:'survey-target',index:i,
       senseRequestId:original.senseRequestId,imageIndex:r.imageIndex,image,result:r,
       coordinates:original.coordinates,registration:original.registration,depthSupport:original.depthSupport,
       placementWritten:false,wholeSurvey:again,fullRead:original.fullRead});
     return {index:i,source:image.source,subject:r.subject,appearance:r.appearance,
       matches:r.visibleMatches,estimatedRadius:r.position?.radiusDescription,open};
   });
   const index=entry({kind:'survey-targets',wholeSurvey:again,result:rows,
      note:'Select an open link with get_knowledge for both judgments and the position evidence for one target. No new observations or placements.'});
   const encoded=pending.map(([key,v])=>[key,JSON.stringify(v)]);
   if(encoded.some(([,t])=>length(t)>LIMIT))return;
   for(const [key,t] of encoded){
     keys.push(key);
     cache.set(key,{text:t,required,number:1,total:1,recoverySlice:true,delivery:{seen:new Set()}});
   }
   return index;
 }
 function readable(tool,text,sources,readKind,origin,expanded,displayTool=tool){
   const wantsRecovery=enabled&&text.length>small;
   const repeat=origin&&size(origin)<=850?origin:undefined;
   const reserve=wantsRecovery?580+(repeat?size(repeat):0)+(tool==='ask_decision'?175:0):0;
   const encoded=encode(displayTool,text,LIMIT-reserve);
   const {texts,bytes}=encoded;
   const key=encoded.token||(()=>{const id=randomUUID();return n=>id+'.'+n})();
   const required=[...new Set(sources)],delivery={seen:new Set(expanded?[]:[1])};
   const keys=[];
   let bookmark;
   if(links&&(expanded||wantsRecovery||texts.length>1)){
     try{bookmark=links.reference(tool,JSON.parse(text),origin)}catch{}
   }
   const tagged=texts.map((original,i)=>{
     if(!wantsRecovery||original.length<=small)return original;
     const value=JSON.parse(original);
     if(!value||typeof value!=='object'||Array.isArray(value)||Object.hasOwn(value,'pageRecovery'))return original;
     const again={kind:'page',pageToken:key(i+1)};
     const pieces={kind:'page',pageToken:randomUUID()+'.chunks'};
     const pageRecovery={
       note:'Already delivered. Only nextPage advances. Reopen a specific missing detail only if it changes a decision. Use again for the whole page in one call. Pieces are small optional fragments for individual fields. Across clients use reopen.',
       again,pieces,...(repeat?{reopen:graphFirst&&bookmark?.tool==='get_knowledge'&&bookmark.args?.kind==='decision'?{tool:'get_knowledge',args:again}:repeat}:{})};
     if(tool==='ask_decision'&&value.detail==='locate'){
       const index=targetDirectory(value,required,again,keys);
       if(index){
         pageRecovery.targets=index;
         pageRecovery.note='Already delivered. Use targets with get_knowledge for a list and direct links to individual results. Use again for the entire survey page in one call. Only nextPage advances. Pieces are tiny optional fragments of this same page.';
       }
     }
     // Use only free space in the authenticated header. Never split an
     // additional page to accommodate a summary, or replace the response.
     const capacity=Math.min(small-size(pageRecovery)-72,LIMIT-length(original)-size(pageRecovery)-72);
     if(capacity>80){
       const summary=require('./result-first.cjs').summary(tool,value,capacity);
       if(summary)pageRecovery.result=summary;
     }
     // Pi retains the front of a result during compaction. Put the actual
     // outcome before optional recovery mechanics in that prefix.
     const wrapped=JSON.stringify({pageRecovery:{result:pageRecovery.result,...pageRecovery},...value});
     if(size(pageRecovery)+25>small||length(wrapped)>LIMIT)throw Error('recovery header too large');
     keys.push(pieces.pageToken);
     cache.set(pieces.pageToken,{required,lazy:{tool:displayTool,original,bookmark,wholePage:again}});
     return wrapped;
   });
   for(let i=0;i<tagged.length;i++){
     if(!expanded&&i===0&&tagged[i]===texts[i])continue;
     keys.push(key(i+1));
     cache.set(key(i+1),{text:tagged[i],required,number:i+1,total:tagged.length,delivery,
        ...(expanded?{expandedTool:tool}:{readKind})});
   }
   savePointers(keys,required,bookmark);
   return {texts:tagged,bytes,key};
 }
 function deliver(tool,text,sources=[],readKind,origin,displayTool=tool){
   // Move run-specific data outside the reusable initial prefix. The first
   // page carries the original clock without counting another observation.
   let timing=false;
   if(pending){
     const clock=firstTiming();
     if(clock){
       const data=JSON.parse(text);
       if(data&&typeof data==='object'&&!Array.isArray(data)&&(!data.wakeContext||data.wakeContext.run===clock.run)){
         const {wakeContext,...body}=data;
         text=JSON.stringify({wakeContext:{...clock,...wakeContext},...body});
         timing=true;
       }
     }
   }
   const {texts,bytes}=readable(tool,text,sources,readKind,origin,false,displayTool);
   if(timing)pending=false;
   return {text:texts[0],bytes,pages:texts.length,largest:Math.max(...texts.map(length)),timing};
 }
 // Retain a full optional expansion in the same cache and capability scope
 // as an ordinary continuation. Reading a summary does not read any full page.
 function keep(tool,text,sources=[],origin){
   const {key}=readable(tool,text,sources,undefined,origin,true);
   return {kind:'page',pageToken:key(1)};
 }
 function inspect(pageToken,authorized){
   const part=cache.get(pageToken);
   return !part?'missing':part.required.every(source=>authorized.includes(source))?'available':'scope-unavailable';
 }
 function read(pageToken,authorized){
   let part=cache.get(pageToken);
   if(!part||!part.required.every(source=>authorized.includes(source)))return null;
   if(part.lazy){
     const {tool,original,bookmark,wholePage}=part.lazy;
     const {texts,token}=encode(tool,original,small,wholePage);
     const required=part.required,delivery={seen:new Set()};
     for(let i=0;i<texts.length;i++){
       // Separate delivery metadata. Reading a recovery slice never counts
       // as a second observation or as a newly issued sensor reference.
       cache.set(i===0?pageToken:token(i+1),{text:texts[i],number:i+1,total:texts.length,required,delivery,recoverySlice:true});
     }
     savePointers(texts.slice(1).map((_,i)=>token(i+2)),required,bookmark);
     part=cache.get(pageToken);
   }
   return part;
 }
 return {deliver,read,inspect,keep,reopen,enableRecovery,attachReadingLinks,readingLink,readingScope};
}
module.exports={createPages,LIMIT};
