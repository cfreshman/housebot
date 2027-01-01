'use strict';
// Full historical reads can repeat the exact same optical evidence for
// every judgment. Factor identical JSON values only. Never join on labels,
// camera proximity, times, similar pixels, or an abbreviated hash.
const {isDeepStrictEqual:equal}=require('node:util');
const size=x=>Buffer.byteLength(JSON.stringify(x));
const plain=x=>x&&typeof x==='object'&&!Array.isArray(x);
const fields=new Set(['frame','presentation','sharedPresentation','camera','views',
 'providedState','decisionRayWitness','lensContext','spatialGrounding','clock',
 'wireQuestionDigests','orderedViews','questionTargets','questionOrder',
 'sharedQuestionIds','criteria','instructions','actorContext','referenceInputs','referenceBinding','note']);
function packed(original){
 if(!Array.isArray(original.observations)||original.observations.length<2||
    original.status!=='ok'||Object.hasOwn(original,'sharedValues')||Object.hasOwn(original,'layoutNote')||
    Object.hasOwn(original,'ungroupedRead'))return;
 // Work on a parsed wire view to account for omitted undefined fields.
 const raw=JSON.stringify(original);
 if(raw.includes('"sameValue":'))return;
 const source=JSON.parse(raw);
 const table=[],known=new Map();
 function walk(node,field,phase){
   if(Array.isArray(node)){
     if(phase===0)node.forEach(v=>walk(v,'item',phase));
     else return node.map(x=>walk(x,'item',phase));
     return;
   }
   if(!plain(node))return node;
   const entries=[];
   for(const [k,v] of Object.entries(node)){
     // Answers, identifiers, coordinates and subjects are kept together.
     if(k==='answer'){entries.push([k,v]);continue}
     if(fields.has(k)&&(plain(v)||Array.isArray(v)||typeof v==='string')){
       const text=JSON.stringify(v);
       if(text.length>80){
         const ref=known.get(text);
         if(!phase){
           if(ref)ref.n++;
           else known.set(text,{n:1});
           // Count children once per distinct parent only. A repeated
           // frame already stores all of its children in the dictionary.
           if(ref)continue;
         }else if(ref.n>1){
           if(ref.index===undefined){
             // Children are added first, so every entry is acyclic.
             const body=walk(v,k,phase);
             ref.index=table.push(body)-1;
           }
           entries.push([k,{sameValue:ref.index}]);continue;
         }
       }
     }
     if(!phase)walk(v,k,phase);
     else entries.push([k,walk(v,k,phase)]);
   }
   return phase?Object.fromEntries(entries):undefined;
 }
 walk(source.observations,'observations',0);
 const observations=walk(source.observations,'observations',1);
 if(!table.length)return;
 const output={layoutNote:'Full result. A field with sameValue N has the exact value in sharedValues[N], starting at zero. Shared fields there use the same rule. Answers and observation IDs remain on each row. The optional ungroupedRead reproduces the same records without shared fields.',
    ...source,observations,sharedValues:table};
 if(size(output)+256>=Buffer.byteLength(raw))return;
 const restored=unpack(output);
 if(!equal(source,restored)||JSON.stringify(restored)!==raw)throw Error('Full read did not round-trip');
 return output;
}
function unpack(value){
 const {layoutNote,sharedValues,...rest}=value;
 const plainValues=[];
 function expand(x){
   if(Array.isArray(x))return x.map(expand);
   if(!plain(x))return x;
   if(Object.hasOwn(x,'sameValue')){
     if(Object.keys(x).length!==1||!Number.isSafeInteger(x.sameValue)||x.sameValue<0||x.sameValue>=plainValues.length)
       throw Error('Invalid shared field');
     return plainValues[x.sameValue];
   }
   return Object.fromEntries(Object.entries(x).map(([k,v])=>[k,expand(v)]));
 }
 for(const v of sharedValues)plainValues.push(expand(v));
 return {...rest,observations:expand(rest.observations)};
}
function full(args,view,pages,scope){
 if(args.detail!=='full'||args.kind&&args.kind!=='decision'||!pages?.keep)return;
 const shared=packed(view);
 if(!shared)return;
 return {...shared,ungroupedRead:pages.keep('get_knowledge',JSON.stringify(view),scope,
  pages.reopen?.('get_knowledge',args,view))};
}
module.exports={packed,unpack,full};
