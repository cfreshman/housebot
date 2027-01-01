'use strict';
// A projection of verified existing links. Neither route takes a sample or
// creates a claim. Explicit reads and advisory context use the same cutoffs.
const {resolve,dirname}=require('node:path');
const load=cfg=>require(resolve(dirname(cfg.knowledgeProposalScript||cfg.knowledgeDb),'../cognition/observation-followups.cjs'));
function register(def,z){
 def.description+=' Kind followups finds later measurements of previously interpreted regions. Filter by entityId, assertionId, source, artifactId, senseRequestId or sample time.';
 def.schema.kind=z.enum([...def.schema.kind.unwrap().options,'followups']).optional();
}
function read(cfg,args,sources){
 const allowed=['kind','entityId','assertionId','source','artifactId','senseRequestId','asof','knownAt','offset','limit','since','until','detail'];
 if(Object.keys(args).some(k=>!allowed.includes(k)))throw Object.assign(Error('Filter followups by entityId, assertionId, artifactId, senseRequestId, source or time.'),{code:'HOUSEBOT_QUERY_ERROR',reason:'wrong-fields'});
 if(args.since&&args.until&&Date.parse(args.since)>Date.parse(args.until))throw Object.assign(Error('The start must be at or before the end.'),{code:'HOUSEBOT_QUERY_ERROR',reason:'time-range'});
 return load(cfg).page({knowledgeDb:cfg.knowledgeDb,sources,args});
}
function related(cfg,tool,args,result,sources){
 const revisits=result.sensoryReceipt?.revisitedChanges;
 const ids=Array.isArray(revisits)?revisits.map(x=>x.artifactId).filter(Boolean):[];
 const items=tool==='get_knowledge'&&['assertion','entity','artifact-links'].includes(args.kind)?result.result:[];
 const owners=new Set();
 for(const item of Array.isArray(items)?items:[]){
   const links=item.artifactId?[item]:item.artifactLinks||[];
   for(const link of links)if(link.active&&link.artifactKind==='appearance-change')owners.add(link.assertionId);
 }
 if(!ids.length&&!owners.size)return;
 const filters={asof:result.asof,knownAt:result.knownAt,limit:Number.MAX_SAFE_INTEGER};
 const view=load(cfg).page({knowledgeDb:cfg.knowledgeDb,sources,args:filters,
    measurementIds:ids.length?ids:undefined,claimIds:owners.size?[...owners]:undefined});
 if(!view.result.length)return;
 const current=new Map(),scope=new Set();
 for(const row of view.result){
  for(const source of row.sources)scope.add(source);
  const key=ids.length?row.artifactId+row.assertionId:row.assertionId;
  if(current.has(key)){current.get(key).comparisons++;continue}
  const {name,predicate,assertionId,entityId,role,assertedAt,artifactId,originalArtifactId,
         observedAt,coverage,appearance,inputArtifactId}=row;
  current.set(key,{name,predicate,assertionId,entityId,role,assertedAt,artifactId,originalArtifactId,
    observedAt,coverage,appearance,inputArtifactId,comparisons:1,
    history:{kind:'followups',assertionId,asof:view.asof,knownAt:view.knownAt}});
 }
 return {sources:[...scope],items:[...current.values()],
    note:'These later looks are measurements, separate from the original claims. A region can be partly visible. Check times and coverage before using it to reassess a belief.'};
}
module.exports={register,read,related};
