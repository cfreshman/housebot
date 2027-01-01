'use strict';
// Preserve unsafe integer *literals* in the agent wire representation. A BigInt
// would fail ordinary JSON serialization. A decimal string also survives paging.
// Fractional and exponent notation retain the transport's normal Number semantics.
const retainsSource=JSON.parse('1',(_key,_value,context)=>context?.source)==='1';
const integer=/^-?\d+$/;
const needsAttention=/(?:^|[:,\[])\s*-?\d{16,}\s*(?=[,}\]]|$)/;
function read(raw){
 if(!needsAttention.test(raw))return JSON.parse(raw);
 if(retainsSource)return JSON.parse(raw,(_key,value,ctx)=>{
   if(typeof value==='number'&&!Number.isSafeInteger(value)&&integer.test(ctx.source))return ctx.source;
   return value;
 });
 // Older Node runtimes lack source tokens on JSON.parse. Keep all quoted
 // strings intact, including escaped quotes. Validate the original grammar first.
 JSON.parse(raw);
 return JSON.parse(raw.replace(/"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g,
 token=>integer.test(token)&&!Number.isSafeInteger(Number(token))?JSON.stringify(token):token));
}
module.exports={read};
