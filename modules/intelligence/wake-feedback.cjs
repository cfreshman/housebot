'use strict';
// Compare public completed outcomes with the scheduled client's receipt IDs.
// Never load a transcript, copy a model answer or inspect private reasoning.
const {DatabaseSync}=require('node:sqlite');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const {location}=require('./wake-outcome.cjs');
// Ask only about actual schedule admissions for this observer. Every completed
// Durable run has one. JSON-scanning the global job history on the 10 s
// startup path can consume the entire budget before a single tool is usable.
function candidates(folder,agent,run){
 let db;
 try{
   db=new DatabaseSync(join(folder,'phone-messages.sqlite'),{readOnly:true});
   db.exec('PRAGMA query_only=on;PRAGMA busy_timeout=0;');
   return db.prepare("SELECT DISTINCT run FROM pi_scheduled_admissions WHERE profile=? AND request=run AND kind='schedule' AND run<>?").all(agent,run).map(v=>v.run);
 }finally{db?.close()}
}
// Only completed, admitted, confidently recorded prior wakes count. Empty
// receipts are exactly the case this coaching must cover; never infer private
// reasoning, force a write, or label a failed/in-progress wake as idle.
function noOperationStreak(rows,load,agent){
 const valid=[];
 for(const row of rows){
   if(row.status!=='completed')break;
   let r;try{r=load(row.id)}catch{break}
   if(!r||r.schema!==1||r.agent!==agent||r.run!==row.id||r.incomplete||r.snapshotWriteFailure||r.firstRequestAt||!Number.isInteger(r.clientCount)||r.clientCount<1||!Number.isFinite(Date.parse(r.updatedAt)))break;
   const groups=['completed','failed','unavailable','inFlight'];
   if(groups.some(k=>!r[k]||typeof r[k]!=='object'||Array.isArray(r[k])||Object.values(r[k]).some(n=>!Number.isInteger(n)||n!==0)))break;
   if((r.newNamedClaims||0)!==0||(r.pinReceipts||0)!==0)break;
   valid.push(r);
 }
 if(valid.length<2)return;
 return {kind:'no-recorded-housebot-operations',consecutiveCompleted:valid.length,
   lastCompletedAt:valid[0].updatedAt,firstCompletedAt:valid.at(-1).updatedAt};
}
function feedbackNote(x){
 if(x?.kind==='no-recorded-housebot-operations')return [
   'Activity feedback: '+x.consecutiveCompleted+' consecutive completed scheduled wakes have no recorded Housebot tool operations (no successful, unavailable or failed calls).',
   'A status or inventory recap is not an investigation. Choose one genuine open uncertainty or useful follow-up from the existing world model and take a relevant authorized tool action now: retrieve needed evidence, inspect a fresh sense, test a hypothesis, or save an already-supported result.',
   'If that action cannot proceed, identify the actual limiting evidence, unavailable capability or tool error. Do not replay the same summary, manufacture a claim, or place an unsupported pin merely to show activity.'
 ].join('\n');
 if(x?.kind==='repeated-public-report')return 'Activity feedback: '+x.priorReports+' Use the evidence and change the next investigative decision instead of repeating the prior report.';
}
function feedback(cfg,agent,run){
 if(!process.env.LOCALAPPDATA||!cfg.state||!agent||!run)return;
 let db;
 try{
   const folder=join(process.env.LOCALAPPDATA,'OrbitLocal');
   const runs=candidates(folder,agent,run);
   if(runs.length<2)return;
   db=new DatabaseSync(join(folder,'coordination.sqlite'),{readOnly:true});
   db.exec('PRAGMA query_only=on;PRAGMA busy_timeout=0;');
   // Inspect the latest actual prior admissions, including failures rather
   // than silently skipping them. Bound lookup/output; discarded busy ticks
   // never entered this admitted request set.
   const recent=db.prepare(`SELECT j.id,json_extract(j.data,'$.status') AS status
     FROM json_each(?) r CROSS JOIN jobs j ON j.id=r.value
     WHERE j.id<>? AND json_extract(j.data,'$.type')='pi-automation'
       AND json_extract(j.data,'$.automation.agent')=?
     ORDER BY j.modified DESC,j.id LIMIT 4`).all(JSON.stringify(runs),run,'pi/'+agent);
   const stalled=noOperationStreak(recent,id=>JSON.parse(readFileSync(location(cfg.state,id),'utf8')),agent);
   if(stalled)return stalled;
   const data=db.prepare(`WITH ends AS (
     SELECT j.id,j.modified,json_extract(j.data,'$.result') AS report
     FROM json_each(?) r CROSS JOIN jobs j ON j.id=r.value
     WHERE j.id<>? AND json_extract(data,'$.type')='pi-automation'
       AND json_extract(data,'$.automation.agent')=? AND json_extract(data,'$.status')='completed'
     ORDER BY j.modified DESC,j.id LIMIT 2)
     SELECT count(*) AS n,count(DISTINCT report) AS variants,max(length(report)) AS characters,
            group_concat(id) AS ids FROM ends WHERE typeof(report)='text' AND trim(report)<>''`).get(JSON.stringify(runs),run,'pi/'+agent);
   if(data?.n!==2||data.variants!==1)return;
   const reports=data.ids.split(',').map(id=>{
     const record=JSON.parse(readFileSync(location(cfg.state,id),'utf8'));
     if(record.agent!==agent||record.run!==id||record.incomplete||record.snapshotWriteFailure||
        Object.keys(record.inFlight||{}).length||!record.receiptIds?.length)return null;
     return record;
   });
   if(reports.some(x=>!x))return;
   const a=new Set(reports[0].receiptIds);
   if(a.size===reports[1].receiptIds.length&&reports[1].receiptIds.every(id=>a.has(id)))return;
   const times=reports.map(r=>r.observationWindows.map(w=>[w.source,w.firstAt,w.lastAt]).sort());
   const different=JSON.stringify(times[0])!==JSON.stringify(times[1]);
   return {kind:'repeated-public-report',characters:data.characters,
     distinctObservationWindows:different,
     priorReports:'The previous two completed reports were identical despite different '+(different?'sample windows.':'receipt IDs.'),
     priorInputTypes:reports.map(r=>[...new Set(r.observationWindows.map(w=>w.type))]),
     priorCommittedClaims:reports.map(r=>r.newNamedClaims)};
 }catch{return}
 finally{db?.close()}
}
module.exports={feedback,noOperationStreak,feedbackNote};
