'use strict';
// Public agent-tool metadata only. No prompts, raw arguments, page tokens,
// model reasoning, media or free-form provider output. The ordinary ledger
// remains authoritative for observations, assertions and committed revisions.
const {mkdirSync,appendFileSync}=require('node:fs');
const {resolve}=require('node:path');
const {createHash,randomUUID}=require('node:crypto');
const hash=v=>createHash('sha256').update(JSON.stringify(v)).digest('hex');
const number=n=>Number.isSafeInteger(n)&&n>=0?n:undefined;
const name=v=>typeof v==='string'&&/^[A-Za-z0-9_.-]{1,120}$/.test(v)?v:undefined;
const ref=v=>typeof v==='string'&&/^(?:(?:entity|pin):)?[a-f0-9]{64}$/i.test(v)?v:undefined;
const list=x=>Array.isArray(x)?x:[];
const ids=xs=>[...new Set(xs.map(ref).filter(Boolean))];
const admission=new Set(['capacity-check','post-load-capacity','reserve','provider-changed','startup-exit','startup-timeout',
 'switch-pending','recovery-pending','variant-unavailable','switch-timeout','paused','queue-busy','startup','unavailable',
 'host-capacity','lease-busy','switch-unavailable','provider-exit','group-unavailable','decision-unavailable','unspecified']);
function selection(args){
 if(!args.questions?.length)return;
 const q=list(args.questions),r=list(args.references);
 return {selectedImages:list(args.images).length,referenceCount:r.length,
   referenceRegionCount:r.filter(v=>Array.isArray(v?.region)).length,
   indexedQuestions:q.filter(v=>number(v?.imageIndex)!==undefined).length,
   distinctQuestionIds:new Set(q.map(x=>x?.id)).size,
   referenceKinds:r.map(v=>['artifactId','geometryId','senseRequestId'].find(k=>v?.[k]))};
}
function canonical(x){
 if(Array.isArray(x))return x.map(canonical);
 if(!x||typeof x!=='object')return x;
 return Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])]));
}
function open(file,record){
 const dir=resolve(file,'../../../cognition/action-traces');
 const {agent,run}=record;
 const target=resolve(dir,run+'.jsonl');
 mkdirSync(dir,{recursive:true});
 const client=randomUUID();
 const append=item=>appendFileSync(target,JSON.stringify({schema:1,agent,run,client,at:new Date().toISOString(),...item})+'\n','utf8');
 append({phase:'open',version:ref(record.version)});
 function start(tool,input={}){
   const call=randomUUID();
   const args=input||{};
   const query=args.operation||args.kind||args.catalog?.method||(tool==='get_knowledge'?'decision':undefined);
   const references=ids([args.entityId,args.entity,args.assertionId,args.decisionEvidenceId,args.evidenceId,args.geometryId,args.artifactId,args.senseRequestId,args.revises,
      ...list(args.decisionEvidenceIds),...list(args.evidenceIds),...list(args.references).flatMap(r=>[r?.artifactId,r?.geometryId,r?.senseRequestId])]);
   const sources=[...new Set([args.source,args.video?.source,...list(args.sources),...list(args.cameras),...list(args.images).map(v=>v?.source)].map(name).filter(Boolean))];
   const keys=Object.keys(args).map(name).filter(Boolean).sort();
   append({phase:'start',call,tool,op:name(query),requestHash:hash(canonical(args)),keys,refs:references,sources,detail:name(args.detail),offset:number(args.offset),limit:number(args.limit),
    selection:selection(args),questions:list(args.questions).map(q=>name(q?.type)),targetHash:typeof args.description==='string'?hash(args.description):undefined});
   return {call,tool,time:performance.now()};
 }
 function finish(mark,result,failed,packet,context,code){
   if(!mark)throw Error('missing start');
   const row=result||{},evidence=ids([row.evidenceId,...Object.values(row.evidenceIds||{}),...list(row.views).flatMap(v=>[v?.visibilityDecisionId,v?.boxDecisionId])]);
   const status=failed?'failed':name(row.status)||'returned';
   const count=[row.observations,row.rows,row.pins,row.result,row.entities,row.assertions,row.citations,row.results,row.items].find(Array.isArray);
   const receipt=row.sensoryReceipt||{};
   const terminal=ids([row.revisionId,row.assertionId,row.entityId,row.geometryReceiptId,receipt.senseRequestId,...list(row.senseRequestIds),...list(row.entries).map(e=>e?.assertionId)]);
   const b=row.best;
   const views=list(row.frame?.views);
   const resolvedReferenceCrops=(views.length?views:[row.frame]).filter(
     v=>v?.referenceBinding?.format==='crop'&&v.derivation?.format==='crop').length;
   append({phase:'finish',call:mark.call,tool:mark.tool,status,code:name(code)||name(row.code),elapsedMs:Math.round(performance.now()-mark.time),
     admissionReason:row.code==='local-vision-admission-unavailable'&&admission.has(row.admissionReason)?row.admissionReason:undefined,
     input:name(row.input)||name(context?.responseOrigin),evidence,terminal,
     version:ref(row.version),commit:name(row.commitCheck?.status),observedAt:typeof row.frame?.observedAt==='string'&&Number.isFinite(Date.parse(row.frame.observedAt))?new Date(row.frame.observedAt).toISOString():undefined,
     count:count?.length,method:name(b?.method),candidateWitnesses:ids(list(b?.decisionEvidenceIds)),placed:row.placementWritten===true||row.status==='pinned',
     ...(mark.tool==='ask_decision'&&resolvedReferenceCrops?{resolvedReferenceCrops}:{}),
     ...(mark.tool==='describe_scene'&&status==='model_hypothesis'?{
       sensoryStatus:name(receipt.status),resultReferenceCount:number(row.sameStills?.references?.length),
       registrationRecovery:name(receipt.registrationRecovery?.mode),
       referenceIssue:name(receipt.error||receipt.registrationRecovery?.initialError||receipt.followupStatus?.error)
     }:{}),
     page:number(packet?.number),pages:number(packet?.pages??packet?.total),responseBytes:typeof packet?.text==='string'?Buffer.byteLength(packet.text):undefined,
     repeatIndexedBytes:number(packet?.repeatIndexedBytes),envelopeBytes:number(packet?.bytes)});
 }
 return {start,finish};
}
module.exports={open};
