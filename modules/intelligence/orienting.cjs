// A new environmental signal can be offered on the first authorized
// opportunity. Repeating a poll never renews a signal. Explicit searches
// and targeted recall remain independent of the ambient delivery record.
const {DatabaseSync}=require('node:sqlite');
const {resolve}=require('node:path');
function orient({directory,agent,run,signals,knowledgeDb,sources,capabilities,recall}){
 const open=signals.filter(s=>s.status==='open'&&Number.isSafeInteger(s.revision));
 if(!open.length)return;
 const result=recall({knowledgeDb,strategies:[],signals:open,
    cue:{orientation:true,automatic:true,limit:open.length,sources,capabilities}});
 if(!result?.result?.length)return;
 const path=resolve(directory,'../notice-history.sqlite');
 let db;
 try{
   db=new DatabaseSync(path);
   db.exec(`PRAGMA busy_timeout=150;
       CREATE TABLE IF NOT EXISTS notice(
         id TEXT NOT NULL, revision INTEGER NOT NULL, agent TEXT NOT NULL,
         run TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(id,revision), UNIQUE(run))`);
   const acknowledge=db.prepare('INSERT OR IGNORE INTO notice(id,revision,agent,run,at) VALUES(?,?,?,?,?)');
   const ready=x=>Number(x.actions?.some(a=>a.tool==='pin_spatial_thing'&&a.args?.entityId)||false);
   const sequence=[...result.result].sort((a,b)=>ready(b)-ready(a)||Date.parse(b.recordedAt)-Date.parse(a.recordedAt));
   for(const item of sequence){
     if(acknowledge.run(item.id,item.revision,agent,run,new Date().toISOString()).changes===1)
       return {optional:true,item,note:'A new observation or discrepancy is available. Check it if it could change what the home knows. An unresolved cue can wait for different evidence.'};
   }
 }finally{db?.close()}
}
module.exports={orient};
