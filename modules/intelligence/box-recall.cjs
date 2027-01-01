'use strict';
// Retrieve a prior Box request by its public target phrase in this client.
// A word in common can prompt a comparison. It cannot identify the thing.
const valid=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const words=s=>new Set(String(s||'').normalize('NFKC').toLowerCase().match(/[\p{L}\p{N}]+/gu)||[]);
const skip=words('a an the and if is are its this that to of in it one at with from on possible visible full recognizable matching clearly most distinct candidate left right foreground background camera view image frame picture crop');
function subject(text,available){
 const title=String(text||'').split(/\b(?:next to|near|beside|at|in|on|behind|below|above|including|excluding|against|with|under|among|not|foreground|background)\b|[,([]/iu)[0];
 const drop=new Set([...skip,...available.flatMap(x=>[...words(x)])]);
 return new Set([...words(title)].filter(w=>!drop.has(w)));
}
function entries(args,result,located,allowed){
 if(result?.status!=='model_hypothesis'||!result.persisted||!result.frame)return [];
 const views=result.frame.views?.length?result.frame.views:[result.frame];
 return (args.questions||[]).flatMap(q=>{
  const a=result.answers?.[q.id],id=result.evidenceIds?.[q.id];
  if(a?.type!=='box'||!valid(id)||!(a.box?.left<a.box?.right&&a.box?.top<a.box?.bottom))return [];
  const paired=located?.results?.find(x=>x.boxId===q.id);
  if(paired&&(paired.status!=='judged'||!['visible','standing','partial'].includes(paired.appearance)))return [];
  const idx=result.targetObservations?.[q.id]?.imageIndex??q.imageIndex??a.imageIndex??(views.length===1?0:-1);
  const v=views[idx];
  if(!v||v.annotated||!allowed.includes(v.source)||!Number.isFinite(Date.parse(v.observedAt)))return [];
  if(views.length>1&&Number.isInteger(q.imageIndex)&&q.imageIndex!==idx)return [];
  return [{id,requested:q.subject,source:v.source,observedAt:v.observedAt}];
 });
}
function create(){
 const prior=new Map(),shown=new Set();
 function plan(args,result,located,allowed){
   const now=entries(args,result,located,allowed);
   const pool=[...prior.values(),...now].filter(v=>allowed.includes(v.source));
   const options=[];
   for(const a of now){
     const l=subject(a.requested,allowed);
     if(!l.size)continue;
     for(const b of pool){
       if(a.source===b.source||a.id===b.id)continue;
       const key=[a.id,b.id].sort().join('/');
       if(shown.has(key))continue;
       const r=subject(b.requested,allowed);
       const common=[...l].filter(v=>r.has(v));
       if(!common.length)continue;
       const affinity=2*common.length/(l.size+r.size);
       const differenceMs=Math.abs(Date.parse(a.observedAt)-Date.parse(b.observedAt));
       options.push({key,a,b,affinity,differenceMs});
     }
   }
   options.sort((x,y)=>y.affinity-x.affinity||x.differenceMs-y.differenceMs);
   const best=options[0];
   const option=best&&{
     meaning:'These requests share wording across cameras. If they could show the same stationary feature, compare the regions. Overlap narrows a search and cannot identify an object or establish its center.',
     targets:[best.b,best.a],receiverSeparationMs:best.differenceMs,
     action:{tool:'spatial_query',args:{operation:'compare_boxes',decisionEvidenceIds:[best.b.id,best.a.id]}}};
   return {option,delivered(){
     for(const e of now)prior.set(e.id,e);
     if(best)shown.add(best.key);
   }};
 }
 return {plan};
}
function follow(result){
 const c=result?.commonPoint;
 if(result?.operation!=='compare_boxes'||result.status!=='cross-view-constraints'||!c)return;
 const r=c.searchRegion;
 if(c.status==='conditional-outer-bound'&&r?.point?.length===3&&r.point.every(Number.isFinite)&&
    Number.isFinite(r.radius)&&r.radius>0){
   return {input:{worldRegion:r},use:'Only if another view could distinguish the target, ask_decision can use this worldRegion with a relevant question. That asks about new observations where the center projects inside a camera. This sphere bounds a conditional search. Its center is not an object location.'};
 }
 if(c.status==='disjoint-under-model')return {use:'Do not triangulate a shared point from this pair. Consider different visible parts, a changed scene or different objects. An independently supported observation can still be useful.'};
}
module.exports={subject,entries,create,follow};
