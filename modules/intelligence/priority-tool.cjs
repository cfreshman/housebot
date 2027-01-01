'use strict';
const path=require('node:path');
function service(cfg){return require(path.resolve(path.dirname(cfg.knowledgeDb),'../cognition/entity-priorities.cjs'))}
function definition(z,cfg){
 const lib=service(cfg),id=z.union([z.string().regex(/^(?:pin|entity):[a-f0-9]{64}$/),z.string().regex(require('./entity-reference.cjs').pattern)]),digest=z.string().regex(/^[a-f0-9]{64}$/);
 const entry=z.object({entityId:id,importance:z.number().int().min(0).max(100),
    basis:z.string().trim().min(1).optional(),mobility:z.enum(lib.mobility).optional(),
    persistence:z.enum(lib.persistence).optional(),previousRevision:digest.nullable().optional()}).strict();
 return {name:'entity_priorities',
    description:'Rank the complete semantic catalog, rate a batch of known entities or inspect one rating history. Importance is a revisable 0–100 judgment of value for understanding everyday life. It is independent of evidence confidence and repetition. Mobility means how much an item changes location. Persistence is its expected relevance over time. Operation rank accepts scope, query, limit and offset. Operation rate takes entries with entityId and importance. The shorter entityRef also works in entityId. Add mobility, persistence or a brief basis when useful. To check for intervening edits use previousRevision from importanceRevision. History takes one entityId. Every name remains available regardless of score. This tool does not change world facts or positions.',
    schema:{operation:z.enum(['rank','rate','history']),scope:z.enum(['physical','nonphysical','all']).optional(),
      query:z.string().optional(),entityId:id.optional(),limit:z.number().int().positive().optional(),offset:z.number().int().nonnegative().optional(),
      through:z.number().int().nonnegative().optional(),entries:z.array(entry).min(1).optional()}};
}
async function query(z,args,cfg){
 const a=z.object(definition(z,cfg).schema).strict().parse(args),lib=service(cfg);
 const error=message=>{throw Object.assign(new Error(message),{code:'ENTITY_PRIORITY_INPUT'})};
 if(a.operation==='rate'){
    if(!a.entries||Object.keys(a).some(k=>!['operation','entries'].includes(k)))error('Rate needs just operation and entries.');
    if(!cfg.knowledgeProposalsEnabled)error('Catalog assessment writes are unavailable.');
    const actor=cfg.actorContext;
    if(!actor?.agent||!['paired','owner-cli','scheduled'].includes(actor.kind))error('An authenticated agent is required.');
    return lib.rate(cfg.knowledgeDb,a.entries,{kind:actor.kind,agent:actor.agent,run:actor.run||require('node:crypto').randomUUID()});
 }
 if(a.entries)error('Only rate accepts assessment entries.');
 if(a.operation==='history'){
   if(!a.entityId||a.query!==undefined||a.scope!==undefined)error('History takes the exact entityId, with optional paging.');
   return lib.history(cfg.knowledgeDb,a);
 }
 return lib.catalog(cfg.knowledgeDb,a);
}
module.exports={definition,query};
