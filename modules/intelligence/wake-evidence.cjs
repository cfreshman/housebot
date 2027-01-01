/* Prior-run metadata only. Never place generated summaries in the system role. */
function previousEvidence(path,agent,run){
 let db;
 try{
  const {DatabaseSync}=require('node:sqlite');
  db=new DatabaseSync(path,{readOnly:true});
  // Let a concurrent commit finish inside the existing client setup budget.
  db.exec('PRAGMA busy_timeout=1500; PRAGMA query_only=ON; BEGIN');
  const rows=db.prepare(`
    SELECT e.source_kind AS kind,
      coalesce(json_extract(metadata,'$.targetSource'),json_extract(metadata,'$.source')) AS source,
      max(e.observed_at) AS observed
    FROM evidence e
    WHERE e.source_kind IN ('decision_evidence','local-scene-description')
      AND json_extract(metadata,'$.actorContext.kind')='scheduled'
      AND json_extract(metadata,'$.actorContext.agent')=?
      AND json_extract(metadata,'$.actorContext.run')<>?
    GROUP BY 1,2 ORDER BY observed DESC`).all(agent,run);
  const latest=rows.filter(r=>Number.isFinite(r.observed)).map(r=>({
   type:r.kind,source:typeof r.source==='string'?r.source:null,
   observedAt:new Date(r.observed*1000).toISOString()
  }));
  let lastSubmission=null;
  if(db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='proposal_submission'").get()){
   const row=db.prepare(`SELECT max(recorded_at) AS at FROM proposal_submission
     WHERE json_extract(actor_json,'$.kind')='scheduled' AND json_extract(actor_json,'$.agent')=?
       AND json_extract(actor_json,'$.run')<>?`).get(agent,run);
   if(Number.isFinite(row?.at))lastSubmission=new Date(row.at*1000).toISOString();
  }
  return {status:'indexed-history',latestPriorObservations:latest,lastPriorNamedSubmissionAt:lastSubmission};
 }catch(error){
  const reason=Number.isSafeInteger(error?.errcode)?'sqlite-'+error.errcode:
    ['TypeError','RangeError','SyntaxError'].includes(error?.name)?error.name:'unclassified';
  return {status:'history-unavailable',reason};
 }finally{db?.close()}
}
module.exports={previousEvidence};
