'use strict';
// Divide one agent request at native judgment boundaries. Never split
// visibility from its Box, ask the same question twice, or swap in a newer
// image. The caller authorizes every block through the ordinary tool.
const discovery=require('./discovery-query.cjs');
const failure=message=>({isError:true,content:[{type:'text',text:message}]});
const valid=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v);
const questionSize=q=>q.type==='locate'?2:1;
function partition(args){
 const items=args.questions||[];
 if(items.reduce((s,q)=>s+questionSize(q),0)<=16)return;
 if(!(args.images?.length||args.source||args.references?.length)||args.worldRegion||args.video)
    throw Error('Use a selected camera image or original still references for a larger survey.');
 if(new Set(items.map(x=>x.id)).size!==items.length)throw Error('Use a distinct id for every survey question.');
 const blocks=[];let group=[],count=0;
 for(const q of items){
   const n=questionSize(q);
   if(count+n>16){blocks.push(group);group=[];count=0}
   group.push(q);count+=n;
 }
 if(group.length)blocks.push(group);
 for(const questions of blocks)discovery.compile({...args,questions});
 return blocks;
}
function originalInput(result){
 const frames=result?.frame?.views?.length?result.frame.views:[result?.frame];
 const stills=result?.sensoryReceipt?.observations?.filter(o=>o.kind==='image');
 if(!result?.persisted||result.status!=='model_hypothesis'||!stills?.length||stills.length!==frames.length)return;
 const refs=[],keys=[];
 for(let index=0;index<frames.length;index++){
    const f=frames[index],images=stills.filter(s=>s.slot===index);
    if(images.length!==1||!f?.source||!valid(f.sha256)||!f.observedAt)return;
    const item=images[0];
    if(!valid(item.artifactId)||item.source!==f.source||item.observedAt!==f.observedAt)return;
    refs.push({artifactId:item.artifactId,format:'original'});
    keys.push([f.source,f.observedAt,f.sha256,f.parentSha256||f.sha256,f.width,f.height]);
 }
 return {refs,keys};
}
function nextInput(args,receipt,questions){
 const original=args.references||receipt?.refs;
 if(!original?.length)throw Error('The first selection was not retained. No new image was substituted.');
 return {questions,references:original,...(args.state!==undefined?{state:args.state}:{})};
}
function bind(invoke,authorize,pages){
 return async function survey(args,extra){
   let blocks;
   try{blocks=partition(args)}catch(e){return failure(e.message)}
   if(!blocks)return invoke(args,extra);
   const sources=new Set(),results=[];
   let first,finished=0;
   for(const [i,questions] of blocks.entries()){
      extra.signal?.throwIfAborted();
      const scope={authorized:false,required:new Set()};
      const input=i?nextInput(args,first,questions):{...args,questions};
      const response=await invoke(input,extra,scope);
      if(!scope.authorized)return failure('The camera or client scope changed. Completed judgments remain in the ledger.');
      for(const s of scope.required)sources.add(s);
      const text=response?.content?.[0]?.text;
      const entry={ids:questions.map(q=>q.id)};
      if(response.isError){entry.error=text;results.push(entry);break}
      const receipt=originalInput(scope.survey);
      if(!receipt||first&&JSON.stringify(receipt.keys)!==JSON.stringify(first.keys)){
        entry.status='unconfirmed';entry.note='Could not verify identical original images for this block.';
        if(!i)entry.firstResponse=JSON.parse(text);
        results.push(entry);break;
      }
      if(!i)first=receipt;
      entry.response=JSON.parse(text);
      results.push(entry);finished+=questions.length;
   }
   const current=await authorize(extra.signal);
   if([...sources].some(s=>!current.includes(s)))return failure('A required source is no longer available.');
   const unresolved=args.questions.slice(finished).map(q=>q.id);
   const value={status:unresolved.length?'incomplete':'model_hypothesis',mode:'shared-original-images',finished,
       requested:args.questions.length,unresolved,blocks:results,
       meaning:'Each listed block is a separate judgment receipt. Completed blocks use the same original camera selections. Repeated input is one sighting. An unresolved question is not a negative detection.'};
   const text=JSON.stringify(value);
   const packet=pages?pages.deliver('ask_decision',text,[...sources]):{text};
   return {content:[{type:'text',text:packet.text}]};
 };
}
module.exports={partition,nextInput,originalInput,bind};
