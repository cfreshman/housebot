'use strict';
// A question is a measuring instrument. It never owns the images, earlier
// judgment, or free-form state. Those are selected for each observation.
const {DatabaseSync}=require('node:sqlite');
const {createHash}=require('node:crypto');
const hash=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex');
const valid=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const failure=(message,reason)=>Object.assign(Error(message),{code:'HOUSEBOT_REFERENCE_INPUT',...(reason?{reason}:{})});
function parts(row){
 const f=row.frame||{},q=row.question;
 const views=Array.isArray(f.views)&&f.views.length?f.views:[f];
 const selected=Number.isInteger(q.imageIndex)&&views.length>1?[views[q.imageIndex]]:views;
 const geometry=selected.map(v=>({
   source:v?.source, crop:v?.region?.normalized||null,
   dimensions:[v?.sourceFrameWidth??v?.width,v?.sourceFrameHeight??v?.height],
   lens:v?.lensEpoch??null,
   registration:v?.registrationGeneration??v?.clock?.cameraRegistrationGeneration??null,
   transform:v?.derivation?.format||null
 }));
 const audio=f.audioCoverage?.source;
 const sources=[...new Set([...views.map(v=>v?.source).filter(Boolean),...(audio?[audio]:[])])];
 return {geometry,sources,time:selected.map(v=>v?.observedAt||row.observedAt),
   digest:selected.map(v=>v?.parentSha256||v?.sha256),mode:f.mode||null,
   state:hash(f.providedState??null),wire:row.wireQuestionSha256,model:row.model,
   method:row.questionBinding,kind:q.type};
}
function extract(row,id){
 const q=row.question;
 if(!valid(row.wireQuestionSha256)||row.questionBinding!=='subject-attribute-v1')
    throw failure('This receipt predates versioned question binding. Read its question and supply a new definition explicitly.');
 const question={id:id||q.id};
 for(const field of ['subject','attribute','instructions','type','criteria','imageIndex'])
   if(Object.hasOwn(q,field)&&q[field]!==null)question[field]=q[field];
 return question;
}
function inspect(previous,current){
 const a=parts(previous),b=parts(current);
 const different=[];
 const compare=(name,x,y)=>{if(JSON.stringify(x)!==JSON.stringify(y))different.push(name)};
 compare('typed question',a.wire,b.wire);
 compare('model',a.model,b.model);
 compare('provided state',a.state,b.state);
 compare('source and framing',a.geometry.map(({source,crop,dimensions})=>[source,crop,dimensions]),
     b.geometry.map(({source,crop,dimensions})=>[source,crop,dimensions]));
 compare('presentation',a.mode,b.mode);
 compare('lens or calibration',a.geometry.map(v=>[v.lens,v.registration,v.transform]),b.geometry.map(v=>[v.lens,v.registration,v.transform]));
 const same=a.digest.length&&a.digest.every(valid)&&JSON.stringify(a.digest)===JSON.stringify(b.digest)&&
     JSON.stringify(a.time)===JSON.stringify(b.time);
 const full=[...a.geometry,...b.geometry].every(v=>v.lens&&v.registration);
 return {previousAt:previous.observedAt,observedAt:current.observedAt,
   sameQuestion:valid(a.wire)&&a.wire===b.wire,
   changedFields:different,alignmentMetadataComplete:full,
   inputRelationship:same?'same recorded inputs':a.time.some(x=>x&&b.time.includes(x))?'shared time':'different sample times',
   note:'A changed judgment can reflect the input, framing or model. This does not establish a physical transition or a lifetime.'};
}
function originals(path,ids){
 const db=new DatabaseSync(path,{readOnly:true});
 try{
   db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=1500; BEGIN');
   const select=db.prepare('SELECT receipt FROM decision_evidence WHERE id=?');
   return ids.map(id=>{
     if(!valid(id))throw failure('Expected a native decision evidence ID.');
     const r=select.get(id);
     if(!r)throw failure('No matching native decision receipt. Use its original decision evidence ID.');
     return JSON.parse(r.receipt);
   });
 }finally{db.close()}
}
function decisionIds(path,values){
 if(!path)return values;
 const db=new DatabaseSync(path,{readOnly:true});
 try{
   db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=1500; BEGIN');
   const byCitation=db.prepare("SELECT source_id FROM evidence WHERE id=? AND source_kind='decision_evidence'");
   return values.map(v=>byCitation.get(v)?.source_id||v);
 }finally{db.close()}
}
function bind(args,cfg){
 const wanted=args.questions.filter(q=>q.repeatOf);
 if(!wanted.length)return;
 const granted=new Set(require('./sensory-tools.cjs').grant(cfg));
 const ids=decisionIds(cfg.knowledgeDb,wanted.map(q=>q.repeatOf)),prior=originals(cfg.evidenceDb,ids);
 const templates=new Map(),rows=new Map(),sources=new Set();
 for(const [i,item]of wanted.entries()){
   const r=prior[i];
   for(const source of parts(r).sources){
     if(!granted.has(source))throw failure('A source of the original question is unavailable in this assignment.');
     sources.add(source);
   }
   const key=item.id;
   if(templates.has(key))throw failure('Choose distinct question IDs in a batch.');
   templates.set(key,extract(r,key));
   rows.set(key,{id:ids[i],receipt:r});
 }
 const questions=args.questions.map(q=>q.repeatOf?templates.get(q.id):q);
 if(new Set(questions.map(q=>q.id)).size!==questions.length)throw failure('Choose distinct question IDs in a batch.');
 return {args:{...args,questions},sources:[...sources],compare(result){
   const entries=[...rows].filter(([key])=>valid(result.evidenceIds?.[key]));
   if(!entries.length)return;
   const current=originals(cfg.evidenceDb,entries.map(([key])=>result.evidenceIds[key]));
   return Object.fromEntries(entries.map(([key,old],i)=>[key,{priorEvidenceId:old.id,
     evidenceId:result.evidenceIds[key],...inspect(old.receipt,current[i])}]));
 }};
}
function expose(z,def){
 const repeat=z.object({id:z.string().min(1).max(80),repeatOf:z.string().regex(/^[a-f0-9]{64}$/)}).strict();
 def.schema.questions=z.array(z.union([def.schema.questions.element,repeat])).min(1).max(16);
 def.description+=' To check for change, a question may use {id,repeatOf} with a native decision ID or its exact ledger citation ID. It reuses the exact question and image index. Choose inputs again. No prior answers or state are copied. Supply any applicable state explicitly. The result highlights differences in recorded conditions.';
}
// Translate world citations only where the typed interface requests native
// decision evidence. Preserve all original frame, source and geometry checks.
function resolveGeometry(tool,args,cfg){
 if(!cfg?.knowledgeDb||!['spatial_query','pin_spatial_thing','best_position_object'].includes(tool))return args;
 const fields=[];
 if(args.decisionEvidenceId)fields.push(args.decisionEvidenceId);
 if(Array.isArray(args.decisionEvidenceIds))fields.push(...args.decisionEvidenceIds);
 if(!fields.length||fields.some(x=>!valid(x)))return args;
 const resolved=decisionIds(cfg.knowledgeDb,fields);
 if(!resolved.every(valid))throw failure('Invalid decision evidence link. Use the original decision ID.','decision-link-invalid');
 if(fields.every((x,i)=>x===resolved[i]))return args;
 const next={...args};
 if(args.decisionEvidenceId)next.decisionEvidenceId=resolved[0];
 if(args.decisionEvidenceIds)next.decisionEvidenceIds=resolved.slice(args.decisionEvidenceId?1:0);
 return next;
}
module.exports={resolveGeometry,parts,extract,inspect,originals,decisionIds,bind,expose};
