'use strict';
// Keep the ordinary single-claim path, including registration, writer,
// idempotence, authorization, readback and delivery. Entries commit separately.
const fail=text=>({isError:true,content:[{type:'text',text}]});
function expose(z,definition){
 const one=z.object({...definition.schema}).strict();
 if(definition.name==='pin_spatial_thing'){
   definition.schema.entries=z.array(one).min(1).optional().describe(
    'Save several positions you selected. Send entries alone. Give each position its own existing entityId or ordinary name, the original measurement IDs and the chosen method. Each entry is checked separately and can carry its own radius.');
   definition.description='One explicit decision to save one or several positions. Use entries for a batch. Inspect the independent commit receipts. '+definition.description;
   return;
 }
 definition.schema.entries=z.array(one).min(1).optional().describe(
   'Several independent findings in one call. Send entries alone. Each entry is a complete ordinary proposal with its own subject and evidence. A later failure does not undo earlier entries.');
 definition.description='When several things deserve records, you can use entries to give each its own name or ID and evidence. A relationship puts both endpoints in memory. '+definition.description;
}
function bind(one,authorize,pages,tool='propose_knowledge',displayTool=tool){
 return async(args,extra)=>{
   if(args.entries===undefined)return one(args,extra);
   if(Object.keys(args).length!==1||!Array.isArray(args.entries)||!args.entries.length)
     return fail('Send entries alone or send a single record at the top level.');
   const records=[];
   const scope=new Set();
   const placementsRequested=tool==='propose_knowledge'?args.entries.filter(e=>e.placement!==undefined).length:0;
   let attempted=0,confirmed=0,claimsConfirmed=0,placementsConfirmed=0;
   try{
     for(const [index,entry] of args.entries.entries()){
       extra.signal?.throwIfAborted();
       // Each single tool verifies authority again, before and after running.
       // Save the actual response sources for the combined continuation.
       const binding={required:new Set(),authorized:false};
       attempted++;
       const result=await one(entry,extra,binding);
       if(!binding.authorized)throw Error('authorization changed');
       for(const name of binding.required)scope.add(name);
       const text=result.content.find(x=>x.type==='text')?.text;
       const claim=binding.committed?.status==='proposed';
       const position=claim&&binding.placement?.status==='pinned'&&binding.placement.entityId===binding.committed.entityId;
       if(claim)claimsConfirmed++;
       if(position)placementsConfirmed++;
       if(result.isError){
         records.push({index,status:'unconfirmed',message:text});
         continue;
       }
       const value=JSON.parse(text);
       if(value.delivery==='paged'){
         // Preserve the first page and the existing client-local chain.
         const checked=claim&&(entry.placement===undefined||position);
         if(checked)confirmed++;
         records.push({index,status:'inspect-receipt',...(claim?{confirmed:checked}:{}),firstPage:value});
         continue;
       }
       const checked=value.commitCheck?.status==='matched'&&(entry.placement===undefined||(position&&value.placementReceipt?.status==='matched'));
       if(checked)confirmed++;
       records.push({index,confirmed:checked,receipt:value});
     }
     const granted=await authorize(extra.signal);
     if([...scope].some(name=>!granted.includes(name)))throw Error('source changed');
     const status=confirmed===records.length?'matched':confirmed||placementsRequested&&claimsConfirmed?'partial':'inspect';
     const output={status,confirmed,attempted,
       ...(placementsRequested?{claimsConfirmed,placementsRequested,placementsConfirmed,
         placementNote:'A complete entry requires both requested writes. A confirmed claim survives a failed position. For that case check the position and retry just pin_spatial_thing if needed.'}:{}),records,
       meaning:'Each indexed record is independent. Matched means the named write and citations were read back. A duplicate is an earlier write. Check any unconfirmed entry before retrying it.'};
     const text=JSON.stringify(output);
     const packet=pages?pages.deliver(tool,text,[...scope],undefined,undefined,displayTool):{text};
     return {content:[{type:'text',text:packet.text}]};
   }catch{
     return fail('The group could not be fully returned. '+attempted+' entries were attempted in order. Earlier writes may be committed. Check individual records before retrying.');
   }
 };
}
module.exports={expose,bind};
