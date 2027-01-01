'use strict';
// Only the identity of a delivered signal is remembered. An explicit lookup
// always bypasses this projection. A changed revision is a different signal.
const {DatabaseSync}=require('node:sqlite');
const path=require('node:path');
const fileFor=directory=>path.resolve(directory,'../notice-history.sqlite');
const token=(id,revision)=>id+':'+revision;
const valid=key=>/^[a-f0-9]{64}:\d+$/.test(key);
function remember(directory,agent,run,at,keys){
 const delivered=keys.filter(valid);
 if(!delivered.length)return;
 const db=new DatabaseSync(fileFor(directory));
 try{
   db.exec(`PRAGMA busy_timeout=300; BEGIN IMMEDIATE;
     CREATE TABLE IF NOT EXISTS cue_delivery(
       agent TEXT NOT NULL, key TEXT NOT NULL, run TEXT NOT NULL,
       recorded TEXT NOT NULL, PRIMARY KEY(agent,key))`);
   const save=db.prepare('INSERT OR IGNORE INTO cue_delivery(agent,key,run,recorded) VALUES(?,?,?,?)');
   for(const key of delivered)save.run(agent,key,run,at);
   db.exec('COMMIT');
 }finally{db.close()}
}
function prior(directory,agent){
 const db=new DatabaseSync(fileFor(directory),{readOnly:true});
 try{
  db.exec('PRAGMA busy_timeout=200; PRAGMA query_only=ON;');
  return new Set(db.prepare('SELECT key FROM cue_delivery WHERE agent=?').all(agent).map(r=>r.key));
 }finally{db.close()}
}
function filter(items,known){
 const result=items.filter(s=>!known.has(token(s.id,s.revision)));
 return {result,omitted:items.length-result.length};
}
module.exports={prior,remember,filter,token,valid};
