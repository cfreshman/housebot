'use strict';
// Combine two explicit agent decisions in one turn. Each writer retains its
// own authorization, input validation, idempotence, trace and readback.
const id=x=>typeof x==='string'&&/^(entity|pin):[a-f0-9]{64}$/.test(x);
const textOf=reply=>reply?.content?.find(x=>x.type==='text')?.text;
const failure=text=>({isError:true,content:[{type:'text',text}]});
function expose(z,def){
 const {name,entityId,...measurement}=require('./spatial-pin-tool.cjs').pinDefinition(z).schema;
 def.schema.placement=z.object(measurement).strict().optional().describe(
  'Also save an accepted position on this subject. Supply the chosen pin_spatial_thing arguments except name and entityId. The claim is confirmed first. The placement has its own receipt. Omit to leave the map unchanged.');
 def.description+=' You may include placement on an individual proposal or any entries item to save that subject’s selected position in the same call. Confirm both results separately.';
}
function captured(result){
 if(!result||result.commitCheck?.status!=='matched'||!id(result.entityId))return;
 const {status,entityId,assertionId,revisionId,duplicate,commitCheck}=result;
 if(status!=='proposed'&&status!=='pinned')return;
 if(!/^[a-f0-9]{64}$/.test(status==='proposed'?assertionId:revisionId))return;
 return {status,entityId,assertionId,revisionId,duplicate,commitCheck};
}
function bind(claim,selectPin,authorize,pages){
 return async(args,extra,outer)=>{
   if(args.placement===undefined)return claim(args,extra,outer);
   const {placement,...content}=args;
   const pin=selectPin();
   if(!pin||!placement||args.withdrawal||typeof placement!=='object'||Array.isArray(placement)||
      ['entityId','name','entries'].some(k=>Object.hasOwn(placement,k)))
     return failure('Supply placement as the selected measurement for this claim’s subject. A withdrawal has no placement.');
   const binding=outer||{required:new Set(),authorized:false};
   const answer=await claim(content,extra,binding);
   if(answer.isError)return answer;
   const receipt=binding.committed;
   if(!binding.authorized||receipt?.status!=='proposed'||!id(receipt.entityId))
      return failure('The subject write could not be confirmed. No position was requested. Check the claim before retrying.');
   const subject=receipt.entityId,follow={required:new Set(),authorized:false};
   let attempted=false;
   try{
     extra.signal?.throwIfAborted();
     attempted=true;
     const placed=await pin({...placement,entityId:subject},extra,follow);
     for(const s of follow.required)binding.required.add(s);
     const allowed=await authorize(extra.signal);
     if(!follow.authorized||[...binding.required].some(s=>!allowed.includes(s)))
       throw Error('authorization changed');
     const body=JSON.parse(textOf(answer));
     const verified=!placed.isError&&follow.committed?.status==='pinned'&&follow.committed.entityId===subject;
     if(verified)binding.placement=follow.committed;
     const positionAnswer=placed.isError?{message:textOf(placed)}:JSON.parse(textOf(placed));
     // Preserve both original page chains, even for a very large answer.
     const main=body.delivery==='paged'?{...receipt,firstPage:body}:body;
     if(main.pageRecovery){
       // The combined result has its own recovery header. Keep the
       // original page handle explicitly available for claim-only reads.
       main.claimRecovery=main.pageRecovery;delete main.pageRecovery;
     }
     const combined={...main,placementReceipt:{status:verified?'matched':'unconfirmed',
       ...(verified?{revisionId:follow.committed.revisionId}:{}),result:positionAnswer},
       completion:verified?'Claim and placement confirmed on the same subject.':
           'Claim confirmed. The position was not confirmed. Inspect the position result before retrying only that part.'};
     const text=JSON.stringify(combined);
     const packet=pages?pages.deliver('propose_knowledge',text,[...binding.required]):{text};
     return {content:[{type:'text',text:packet.text}]};
   }catch{
     return failure('The claim was confirmed. '+(attempted?'The position result is unknown. Check both records before retrying.':'The position was not attempted.'));
   }
 };
}
module.exports={expose,captured,bind};
