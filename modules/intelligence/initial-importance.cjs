'use strict';
// A first judgment can travel with the subject the scheduled observer
// is saving. Ratings are optional and never become factual evidence.
const lib=require('./priority-tool.cjs');
const valid=id=>typeof id==='string'&&/^(entity|pin):[a-f0-9]{64}$/.test(id);
function expose(def,z){
 def.schema.importance=z.number().int().min(0).max(100).optional().describe(
  'Your estimate of this subject’s importance to everyday life, from 0 to 100. Sets an initial rating only. Use entity_priorities for later changes, mobility or persistence.');
}
function split(args){
 if(args.importance===undefined)return {record:args};
 const {importance,...record}=args;
 if(record.withdrawal||!Number.isInteger(importance)||importance<0||importance>100)
    throw Object.assign(Error('Only a subject being saved can receive an integer importance of 0 to 100.'),{code:'ENTITY_PRIORITY_INPUT'});
 return {record,importance};
}
async function finish(z,cfg,result,importance){
 if(importance===undefined)return result;
 const id=result?.entityId;
 if(!result||!valid(id)||!['pinned','proposed'].includes(result.status)||
    result.commitCheck?.status!=='matched'||cfg?.actorContext?.kind!=='scheduled'||
    !cfg.actorContext.run||!cfg.actorContext.agent||!cfg.knowledgeProposalsEnabled)
    return {...result,initialRating:{status:'not-recorded',reason:'No confirmed writable subject.'}};
 try{
   const rating=await lib.query(z,{operation:'rate',entries:[{entityId:id,importance,previousRevision:null}]},cfg);
   const observed=rating.result?.[0];
   if(rating.commitCheck?.status!=='matched'||observed?.entityId!==id||!observed.importanceRated||observed.importance!==importance)
     throw Error('rating not verified');
   return {...result,initialRating:{status:observed.changed?'recorded':'unchanged',
     importance:observed.importance,importanceRevision:observed.importanceRevision}};
 }catch{
   // Preserve the successful world commit. A new or concurrent judgment
   // cannot be replaced by replaying the earlier observation.
   try{
     const existing=await lib.query(z,{operation:'history',entityId:id,limit:1},cfg);
     const prior=existing.result?.[0];
     if(prior?.entityId===id&&prior.importanceRated)return {...result,initialRating:{
       status:'prior-rating-retained',importance:prior.importance,importanceRevision:prior.importanceRevision,
       note:'Use entity_priorities to revise the earlier rating.'}};
   }catch{}
   return {...result,initialRating:{status:'unconfirmed',note:'Check entity_priorities history. The original subject write is unchanged.'}};
 }
}
module.exports={expose,split,finish};
