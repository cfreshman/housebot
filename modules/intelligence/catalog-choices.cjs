'use strict';
// Match registry names, not physical identity. No placement is made until
// the explorer explicitly sends a pin request with an identity and method.
const {DatabaseSync}=require('node:sqlite');
const text=s=>typeof s==='string'?s.trim().replace(/\s+/gu,' '):'';
const normalized=s=>text(s).normalize('NFKC').toLowerCase();
const terms=x=>new Set(normalized(x).match(/[\p{L}\p{N}]+/gu)||[]);
const stop=terms('a an the is in to of for this that on at as or from from and of if whole region shown source selected visible here appears around side part view looking image frame still camera candidate crop center centre central left right far front back rear upper lower foreground background middle adjacent farthest nearest partially cropped partial possible object form near same like with by directly only uncertain appearance');
// Approximate word forms are for retrieval only. Equality and write
// arguments below always use the original unmodified name.
function wordForm(w){
 if(!/^[a-z]{4,}$/.test(w))return w;
 if(/[^aeiou]ies$/.test(w))return w.slice(0,-3)+'y';
 if(/(?:ch|sh|ss|zz|x)es$/.test(w))return w.slice(0,-2);
 if(/s$/.test(w)&&!/(?:ss|us|is)$/.test(w)&&/[aeiouy]/.test(w.slice(0,-2)))return w.slice(0,-1);
 return w;
}
function identityIndex(knowledgeDb,sources,exclude){
 let db;
 try{
   db=new DatabaseSync(knowledgeDb,{readOnly:true});
   db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=0; BEGIN');
   const rows=db.prepare(`SELECT e.id AS entityId,e.label AS name,
       EXISTS (SELECT 1 FROM assertion a WHERE a.entity_id=e.id AND a.semantics='named-spatial-pin') AS pinned
       FROM entity e WHERE e.kind IN ('physical-entity','spatial-pin') ORDER BY e.id`).all().filter(r=>r.entityId!==exclude);
   const ignore=new Set([...stop,...sources.flatMap(s=>[...terms(s)])]);
   // Isolate the subject from filing times, view labels and relational
   // qualifiers. They identify context, not what is being compared.
   const titleFor=x=>normalized(x).replace(/\b\d{4}-\d\d-\d\d(?:[ t]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:z|[+-]\d\d:\d\d)?)?/gu,' ')
       .split(/\b(?:in|with|near|beside|behind|across|between|above|below|under|beneath|among|by|from|inside|at|on|next to|in front of|towards?|including|excluding|observed|reported|seen)\b|[,([]/u)[0];
   const tokenize=title=>new Set([...terms(title)].filter(t=>!ignore.has(t)).map(wordForm));
   const tokens=x=>tokenize(titleFor(x));
   const n=new Map();
   for(const r of rows){
     r.literal=new Set([...terms(titleFor(r.name))].filter(t=>!ignore.has(t)));
     r.words=tokens(r.name);
     r.aliases=titleFor(r.name).split(/\s+or\s+|\//u).map(tokenize).filter(x=>x.size>0);
     for(const t of r.words)n.set(t,(n.get(t)||0)+1);
   }
   const weight=set=>[...set].reduce((a,t)=>a+Math.log((rows.length+1)/((n.get(t)||0)+1)),0);
   function compact(r){return {name:r.name,entityId:r.entityId,hasPlacement:r.pinned===1}}
   return (subject,omit,near=[])=>{
     if(!subject)return {};
     const same=rows.filter(r=>r.entityId!==omit&&normalized(r.name)===normalized(subject));
     if(same.length===1)return {exactNameMatch:compact(same[0])};
     const literal=new Set([...terms(titleFor(subject))].filter(t=>!ignore.has(t)));
     const target=tokens(subject);
     const ranked=[];
     for(const r of rows){
       if(r.entityId===omit)continue;
       const nameHead=[...r.words].at(-1),subjectHead=[...target].at(-1);
       const shared=[...r.words].filter(t=>target.has(t));
       const alternative=r.aliases.length>1&&r.aliases.some(alias=>[...alias].every(t=>target.has(t)));
       // A closed compound and an independent noun may refer to related
       // topics. Require the same neighboring word as well as a shared end.
       const a=[...r.words],b=[...target];
       const compound=a.some((t,i)=>i>0&&b.some((u,j)=>j>0&&a[i-1]===b[j-1]&&
          t!==u&&Math.min(t.length,u.length)>=4&&
          (t.endsWith(u)&&t.length-u.length>=3||u.endsWith(t)&&u.length-t.length>=3)));
       const sequence=[...target];
       const contiguous=shared.length>1&&[...r.words].some((a,i,words)=>i+1<words.length&&
         target.has(a)&&sequence[sequence.indexOf(a)+1]===words[i+1]);
       const prior=near.find(v=>v.entityId===r.entityId);
       if(!contiguous&&!alternative&&!compound&&!(shared.length>=2&&prior)&&nameHead!==subjectHead&&!((r.words.size===1&&target.has(nameHead))||(target.size===1&&r.words.has(subjectHead))))continue;
       const overlap=weight(shared);
       // Inflection alone should not displace a literal match. The
       // original plural can distinguish a group from an individual.
       const literalMatch=[...r.literal].some(t=>literal.has(t));
       const similarity=overlap/weight(new Set([...target,...r.words]))+(contiguous?1:(alternative||compound)?0.5:0);
       if(overlap>0)ranked.push([similarity+(prior?.iou||0),r,prior,literalMatch||!!prior]);
     }
     ranked.sort((a,b)=>Number(b[3])-Number(a[3])||b[0]-a[0]);
     const visible=ranked.slice(0,2);
     const placed=ranked.find(x=>x[1].pinned&&(ranked[0][0]<1||x[0]>=1));
     if(placed&&!visible.includes(placed))visible.push(placed);
     return visible.length?{relatedNames:visible.map(([,row,prior])=>({...compact(row),...(prior?{earlierArea:{observedAt:prior.observedAt,assertionId:prior.assertionId,boxIoU:+prior.iou.toFixed(3)}}:{})}))}:{};
   };
 }finally{db?.close()}
}
function choices(knowledgeDb,tool,args,result,sources,evidenceDb){
 const cat=result?.catalog;
 if(!cat||!Array.isArray(cat.candidates)||!cat.candidates.length)return;
 const lookup=identityIndex(knowledgeDb,sources);
 let options=0,exact=0;
 let context;
 if(tool==='ask_decision'&&evidenceDb){
   try{
     const {resolve,dirname}=require('node:path');
     const links=require(resolve(dirname(knowledgeDb),'../cognition/box-context.cjs'));
     context=links.contextualize(knowledgeDb,evidenceDb,cat.candidates.map(x=>x.decisionEvidenceId),sources);
   }catch{/* Prior names remain available without an image-area comparison. */}
 }
 const candidates=cat.candidates.map(row=>{
   const subject=tool==='ask_decision'?args.questions?.find(q=>q.id===row.questionId)?.subject:row.subject;
   const match=lookup(subject,undefined,context?.get(row.decisionEvidenceId));
   if(match.exactNameMatch)exact++;
   const shown={...row,...match};
   if(!Array.isArray(row.options))return shown;
   shown.options=row.options.map(option=>{
     if(!option.arguments)return option;
     options++;
     if(!match.exactNameMatch||option.arguments.entityId||option.arguments.name)return option;
     return {...option,arguments:{...option.arguments,entityId:match.exactNameMatch.entityId}};
   });
   return shown;
 });
 return {catalog:{...cat,candidates,
    sighting:'If a familiar object may have been seen again, you can use propose_knowledge with its entityId in entity, predicate possible sighting, the evidenceIds and what fits or differs in value. This does not identify it conclusively or move its pin.',
    use:'If the target and location fit, choose a method and use its arguments with pin_spatial_thing. Confirm the entityId or supply a short stable name for a new object. Related names are search results. earlierArea measures overlap with a previously cited box on the same registered view. Objects and surroundings can overlap. A prior placement needs an explicit revision.'},
    summary:{targets:candidates.length,options,exact}};
}
function nameContext(cfg,args,result){
 if(!result.created||args.entityType!=='physical')return result;
 const links=identityIndex(cfg.knowledgeDb,cfg.authorizedSources||[],result.entityId)(args.name);
 if(!links.relatedNames?.length)return result;
 return {...result,...links,note:'This name has no assertion yet. These are possible prior subjects based on words only. If the evidence may show one of them again, a possible sighting claim on the prior ID can preserve uncertainty. Use the new ID when there is evidence of a distinct subject. Original observations already have their own IDs and dates.'};
}
module.exports={choices,nameContext,identityIndex};
