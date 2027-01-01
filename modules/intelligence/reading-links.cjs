'use strict';
// A bookmark can tell the SAME authorized agent which ordinary *read* to
// request after compaction or client turnover. Never store rendered pages,
// media, page tokens or arbitrary query text. A lookup never executes a
// request and cannot restore a session or supply authority to read a record.
const {createHash}=require('node:crypto');
const {DatabaseSync}=require('node:sqlite');
const {resolve,dirname}=require('node:path');
const {existsSync}=require('node:fs');
const hash=value=>createHash('sha256').update(JSON.stringify(value)).digest('hex');
const receipt=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s);
const entity=s=>typeof s==='string'&&/^(?:entity|pin):[0-9a-f]{64}$/.test(s);
function reference(tool,value,origin){
 const args=origin?.args;
 if(origin?.tool==='get_knowledge'){
   const q=args||{};
   const single=q.kind==='decision'&&receipt(q.evidenceId)?{kind:'decision',evidenceId:q.evidenceId}
      :q.kind==='assertion'&&receipt(q.assertionId)?{kind:'assertion',assertionId:q.assertionId}
      :q.kind==='citations'&&receipt(q.evidenceId)?{kind:'citations',evidenceId:q.evidenceId}
      :q.kind==='entity'&&entity(q.entityId||q.entity)?{kind:'entity',entityId:q.entityId||q.entity}:null;
   if(single){
     for(const k of ['asof','knownAt','since','until']){
       if(typeof q[k]==='string'&&q[k].length<=40&&Number.isFinite(Date.parse(q[k]))&&
           /^[0-9TZ:+.\-]+$/.test(q[k]))single[k]=q[k];
     }
     return {tool:'get_knowledge',args:single};
   }
 }
 if(origin?.tool==='sense_reference'&&receipt(args?.senseRequestId))
   return {tool:'sense_reference',args:{senseRequestId:args.senseRequestId}};
 if(!value||typeof value!=='object')return;
 const sid=value.senseRequestId||value.sensoryReceipt?.senseRequestId||value.senseRequestIds?.[0];
 if(receipt(sid))return {tool:'sense_reference',args:{senseRequestId:sid}};
 if(receipt(value.assertionId))return {tool:'get_knowledge',args:{kind:'assertion',assertionId:value.assertionId}};
 if(entity(value.pinId))return {tool:'query_spatial_pins',args:{operation:'resolve',name:value.pinId}};
 const boxId=value.views?.[0]?.boxDecisionId||value.observations?.[0]?.id||Object.values(value.evidenceIds||{})[0];
 if(receipt(boxId))return {tool:'get_knowledge',args:{kind:'decision',evidenceId:boxId}};
}
function create(cfg,agent){
 if(!cfg?.knowledgeDb||!agent)return;
 const file=resolve(dirname(cfg.knowledgeDb),'../cognition/reading-links.sqlite');
 function remember(keys,required,action){
   if(!keys.length||!action||!required.every(x=>typeof x==='string'))return;
   const db=new DatabaseSync(file);
   try{
     db.exec('PRAGMA busy_timeout=120; BEGIN IMMEDIATE; CREATE TABLE IF NOT EXISTS reading_link (key TEXT PRIMARY KEY,scope TEXT NOT NULL,action TEXT NOT NULL)');
     const insert=db.prepare('INSERT OR IGNORE INTO reading_link(key,scope,action) VALUES(?,?,?)');
     for(const key of new Set(keys))insert.run(hash([agent,key]),JSON.stringify(required.map(hash)),JSON.stringify(action));
     db.exec('COMMIT');
   }finally{db.close()}
 }
 function lookupScoped(key,authorized){
   if(typeof key!=='string'||!existsSync(file))return;
   const db=new DatabaseSync(file,{readOnly:true});
   try{
     db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=120');
     const r=db.prepare('SELECT scope,action FROM reading_link WHERE key=?').get(hash([agent,key]));
     if(!r)return;
     const ok=new Set(authorized.map(hash));
     const scope=JSON.parse(r.scope);
     if(!scope.every(x=>ok.has(x)))return;
     const required=authorized.filter(x=>scope.includes(hash(x)));
     const action=JSON.parse(r.action);
     // Reconstruct only the allowlisted selectors, even for a damaged row.
     if(action?.tool==='query_spatial_pins'&&entity(action.args?.name))
       return {action:{tool:'query_spatial_pins',args:{operation:'resolve',name:action.args.name}},required};
     const safe=reference(null,null,action);
     if(safe)return {action:safe,required};
   }finally{db.close()}
 }
 function lookup(key,authorized){return lookupScoped(key,authorized)?.action}
 return {remember,lookup,lookupScoped,reference};
}
module.exports={create,reference};
