'use strict';
// Agent-authored product feedback, separate from assertions about the world.
// Only the authenticated scheduled binding supplies agent/run; links are opaque.
const {DatabaseSync}=require('node:sqlite');
const {createHash}=require('node:crypto');
const {resolve,dirname}=require('node:path');
const {mkdirSync,readFileSync}=require('node:fs');
function definition(z){return {name:'log_feedback',description:'Record an agent-authored suggestion, missing capability, confusing tool response, failure, or improvement idea for the Housebot developers. Explain what you were trying to accomplish and what would help. Attach exact reference IDs (sense request, artifact, geometry, evidence, assertion, entity, tool, or other resource) when useful. This does not modify the world model, tools, or behavior; it creates a durable historical feedback record.',schema:{message:z.string().trim().min(1).max(4000),desiredOutcome:z.string().trim().max(2000).optional(),tags:z.array(z.string().trim().min(1).max(80)).max(16).optional(),references:z.array(z.object({kind:z.string().trim().min(1).max(80),id:z.string().trim().min(1).max(400),note:z.string().trim().max(500).optional()}).strict()).max(24).optional()}}}
function dbPath(cfg){return resolve(dirname(cfg.knowledgeDb),'../cognition/agent-feedback.sqlite')}
function query(z,args,cfg){
 const data=z.object(definition(z).schema).strict().parse(args),actor=cfg.actorContext;
 if(actor?.kind!=='scheduled'||!actor.agent||!actor.run)throw Error('Feedback requires assigned Housebot agent context.');
 const at=new Date().toISOString(),message=data.message,desiredOutcome=data.desiredOutcome??null,
  tags=[...new Set(data.tags||[])].sort(),references=(data.references||[]).map(r=>({kind:r.kind,id:r.id,...(r.note?{note:r.note}:{})}));
 const record={agent:actor.agent,run:actor.run,message,desiredOutcome,tags,references};
 const feedbackId=createHash('sha256').update(JSON.stringify(record)).digest('hex');
 const file=dbPath(cfg);mkdirSync(dirname(file),{recursive:true});
 let promptVersion=null;
 try{promptVersion=createHash('sha256').update(readFileSync(resolve(cfg.state,'../docs/HOUSEBOT-PROMPT.md'))).digest('hex')}catch{}
 const db=new DatabaseSync(file);
 try{
  db.exec('PRAGMA busy_timeout=5000; CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY,agent TEXT NOT NULL,run TEXT NOT NULL,recorded_at TEXT NOT NULL,prompt_version TEXT,message TEXT NOT NULL,desired_outcome TEXT,tags_json TEXT NOT NULL,references_json TEXT NOT NULL); CREATE INDEX IF NOT EXISTS feedback_by_time ON feedback(recorded_at);');
  const result=db.prepare('INSERT OR IGNORE INTO feedback VALUES(?,?,?,?,?,?,?,?,?)').run(feedbackId,actor.agent,actor.run,at,promptVersion,message,desiredOutcome,JSON.stringify(tags),JSON.stringify(references));
  const saved=db.prepare('SELECT id,recorded_at FROM feedback WHERE id=?').get(feedbackId);
  if(!saved)throw Error('Feedback not persisted.');
  return {status:'saved',feedbackId:saved.id,recordedAt:saved.recorded_at,duplicate:result.changes===0,referenceCount:references.length,note:'Developer feedback saved. References are agent-supplied links, not verified world facts.'};
 }finally{db.close()}
}
module.exports={definition,query,dbPath};
