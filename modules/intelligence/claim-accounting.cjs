// A failed tool reply can follow a committed submission. Distinguish the two.
function reconcile(record,knowledgeDb){
 if(!record.failed?.propose_knowledge&&!record.inFlight?.propose_knowledge)return;
 let db;
 try{
  const {DatabaseSync}=require('node:sqlite');
  db=new DatabaseSync(knowledgeDb,{readOnly:true});
  db.exec('PRAGMA busy_timeout=250; PRAGMA query_only=ON; BEGIN');
  const found=db.prepare(`SELECT s.assertion_id,s.timing_json
    FROM proposal_submission s JOIN assertion a ON a.id=s.assertion_id
    WHERE json_extract(s.actor_json,'$.kind')='scheduled'
      AND json_extract(s.actor_json,'$.run')=? AND json_extract(s.actor_json,'$.agent')=?
      AND a.semantics IN ('model-consolidation-hypothesis','entity-relation-hypothesis')
      AND NOT EXISTS (SELECT 1 FROM proposal_submission prior WHERE prior.assertion_id=s.assertion_id
        AND (prior.recorded_at,prior.writer_key)<(s.recorded_at,s.writer_key))`).all(record.run,record.agent);
  const seen=new Set(record.claimIds||[]);
  const missing=found.filter(r=>!seen.has(r.assertion_id));
  record.claimAccounting={status:'checked',ledgerCount:found.length,additional:missing.length};
  for(const row of missing){
    const t=JSON.parse(row.timing_json);
    seen.add(row.assertion_id);
    if(t.openQuestion)record.questionsOpened=(record.questionsOpened||0)+1;
    if(t.resolvesQuestionId)record.questionsResolved=(record.questionsResolved||0)+1;
    if(t.forecast?.expectation)record.conditionalPredictions++;
    if(t.observedChange)record.reportedChanges=(record.reportedChanges||0)+1;
  }
  record.claimIds=[...seen];
  record.newNamedClaims+=missing.length;
  record.unacknowledgedCommits=(record.unacknowledgedCommits||0)+missing.length;
 }catch{record.claimAccounting={status:'unavailable'}}
 finally{db?.close()}
}
module.exports={reconcile};
