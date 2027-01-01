'use strict';
// Keep one row for every item chosen by the actual query. Preserve exact
// records and all auxiliary links, including the temporal continuation.
const bytes=v=>Buffer.byteLength(JSON.stringify(v));
function short(value,n){
 if(typeof value!=='string')return;
 return value.length<=n?value:Array.from(value).slice(0,n-1).join('')+'…';
}
function compact(view,args,pages,sources,original=view){
 if(!pages?.keep||args.detail==='full'||view.status!=='ok'||!Array.isArray(view.result)||view.result.length<2)return view;
 const inventory=args.kind==='inventory';
 if(!inventory&&args.kind!=='questions')return view;
 if(inventory&&(args.query||args.entityId))return view;
 const data=view.result.map(row=>{
   const {name,importance,importanceRated,entityId,entityRef}=row;
   const common={name,...(entityRef?{entityRef}:{entityId}),importance:importanceRated?importance:undefined};
   if(inventory)return {...common,placement:row.placement,mobility:row.mobility,persistence:row.persistence};
   return {...common,questionId:row.questionId,question:short(row.question,155),revisitWhen:short(row.nextEvidence,125),
     ...(row.questionCount>1?{questionCount:row.questionCount}:{})};
 });
 const {status,kind,total,questionCount,offset,hasMore,nextPage,asof,knownAt,revision}=view;
 const first={status,kind,detail:'brief',total,questionCount,offset,hasMore,asof,knownAt,revision,
    recentOutcomes:view.recentOutcomes,activeInquiry:view.activeInquiry,
    result:data,nextPage:nextPage&&{...nextPage,detail:'brief'},
    note:inventory?'Importance 0–100, omitted when unrated. Use entityRef as entityId. Search areas and reverse surfaces leave position unresolved. Use get_knowledge with fullRead for all IDs, revisions and times.':
       'Question topics, ranked by household importance when available. An ellipsis marks an excerpt. These are open issues, not instructions to repeat a test. Use entityRef as entityId. Use get_knowledge kind assertion with questionId as assertionId for a specific topic, or fullRead for exact wording, sources and all pending IDs.'};
 // Keep the *original* response, never another shortened view. Access
 // requires the same scoped client and its currently authorized sources.
 if(bytes(first)+250>=bytes(view))return view;
 return {status,kind,fullRead:pages.keep('get_knowledge',JSON.stringify(original),sources,
    pages.reopen?.('get_knowledge',{...args,detail:'full'},original)),...first};
}
module.exports={compact};
