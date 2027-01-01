'use strict';
// Per-client aliases for already disclosed placement arguments. The ordinary
// pin adapter still validates identity, receipts, calibration and revision.
const {randomBytes}=require('node:crypto');
const {DatabaseSync}=require('node:sqlite');
const channels=new WeakMap();
const invalid=message=>Object.assign(Error(message),{code:'HOUSEBOT_PIN_INPUT'});
const allowed=new Set(['name','entityId','decisionEvidenceIds','geometryId','geometryReceiptId','candidateId','catalog','mapEntity','revises']);
function open(channel,dbFile){
 const byKey=new Map(),byPayload=new Map();
 function offer(input,sources){
   if(!input||Object.keys(input).some(k=>!allowed.has(k)))return;
   if(!input.mapEntity&&!input.geometryId&&!input.decisionEvidenceIds?.length)return;
   const bound=!!(input.entityId||input.name);
   const payload=JSON.stringify([input,sources]);
   let key=byPayload.get(payload);
   if(!key){
     do{key='P'+randomBytes(6).toString('hex')}while(byKey.has(key));
     byPayload.set(payload,key);
     byKey.set(key,{args:structuredClone(input),sources:[...sources],bound});
   }
   return {selection:key};
 }
 function show(item){
   if(!item||!Array.isArray(item.actions))return item;
   const actions=item.actions.map(a=>{
     if(a.tool!=='pin_spatial_thing')return a;
     const short=offer(a.args,item.sources||[]);
     return short?{...a,shortForm:short}:a;
   });
   return {...item,actions};
 }
 function catalog(result){
   if(!result.catalog?.candidates?.length)return result;
   const candidates=result.catalog.candidates.map(c=>({...c,
     options:(c.options||[]).map(o=>{
       const short=offer(o.arguments,c.source?[c.source]:[]);
       return short?{...o,shortForm:short,...(o.arguments.name||o.arguments.entityId?{}:{alsoSupply:'name or entityId'})}:o;
     })}));
   return {...result,catalog:{...result.catalog,candidates}};
 }
 function expand(input,scope){
   if(!input.selection)return input;
   const choice=byKey.get(input.selection);
   if(!choice)throw invalid('That selection is not in this client. Use the original decision or geometry arguments.');
   if(choice.sources.some(s=>!scope.includes(s)))throw invalid('The inputs of that placement are no longer authorized.');
   const {selection,...identity}=input;
   if(Object.keys(identity).some(k=>!['entityId','name'].includes(k)))throw invalid('Use the selection with its requested identity or the complete original arguments.');
   if(choice.bound&&Object.keys(identity).some(k=>choice.args[k]!==identity[k]))throw invalid('This selection already has a different subject. Use the full fields to make a different choice.');
   if(!choice.bound&&!identity.entityId&&!identity.name)throw invalid('Give the intended entityId or a stable name with this selection.');
   const full=choice.bound?{...choice.args}:{...choice.args,...identity};
   if(full.entityId&&full.revises){
     let db;
     try{
       db=new DatabaseSync(dbFile,{readOnly:true});
       const row=db.prepare(`SELECT a.id FROM assertion a WHERE a.id=? AND a.entity_id=? AND a.semantics='named-spatial-pin'
          AND NOT EXISTS(SELECT 1 FROM relation WHERE kind='revises-spatial-pin' AND target_id=a.id)`).get(full.revises,full.entityId);
       if(!row)throw invalid('The offered revision has changed. Resolve the current pin first.');
     }finally{db?.close()}
   }
   return full;
 }
 const client={show,catalog,expand};
 channels.set(channel,client);
 return client;
}
function annotate(channel,notice){
 const client=channels.get(channel);
 if(!client||!notice?.item)return notice;
 return {...notice,item:client.show(notice.item)};
}
function exposure(packet){
 return new Set(packet.text.match(/"selection":"P[0-9a-f]{12}"/g)||[]).size;
}
function extend(z,def){
 def.schema.selection=z.string().regex(/^P[0-9a-f]{12}$/).optional()
   .describe('Instead of copying the full arguments, use the exact selection from a shortForm in this client. For an unbound object also supply its name or entityId. This saves a placement.');
}
module.exports={open,annotate,exposure,extend};
