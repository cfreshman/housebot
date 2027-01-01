'use strict';
// Compact, non-persistent projection of an already returned Jev decision receipt.
// A named node reference describes the question's requested subject, not identity recognition.
const {DatabaseSync}=require('node:sqlite');
const {latestProperties}=require('./graph-first.cjs');
const norm=s=>typeof s==='string'?s.trim().replace(/\s+/g,' ').toLowerCase():'';
const exactRef=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
function nodeDirectory(path){
 if(!path)return ()=>undefined;
 const db=new DatabaseSync(path,{readOnly:true});let rows;
 try{db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=400');rows=db.prepare("SELECT id,label FROM entity WHERE kind IN ('physical-entity','nonphysical-entity','spatial-pin')").all()}
 finally{db.close()}
 return subject=>{
  const byId=rows.filter(r=>r.id===subject),byName=rows.filter(r=>norm(r.label)===norm(subject));
  const row=byId.length===1?byId[0]:byName.length===1?byName[0]:undefined;
  return row?{id:row.id,name:row.label}:undefined;
 };
}
function answer(a){
 if(!a||typeof a!=='object')return undefined;
 if(a.type==='choice'){
  const probabilities=a.probabilities||{},entries=Object.entries(probabilities).filter(([,p])=>typeof p==='number');
  return {type:a.type,value:a.value,probability:probabilities[a.value],alternatives:entries.filter(([key])=>key!==a.value).sort((x,y)=>y[1]-x[1]).slice(0,2).map(([value,probability])=>({value,probability}))};
 }
 if(a.type==='noul')return {type:a.type,probability:a.probability};
 if(a.type==='box')return {type:a.type,bounds:a.box,confidence:a.confidence,confidenceType:a.confidenceType};
 // Other typed answers (scores and temporal groundings) are already small structured values.
 return a;
}
async function compact({result,questions,pairs,knowledgeDb,readProperty,positionEstimates}){
 if(result?.status!=='model_hypothesis'||!result.persisted||!result.answers||!result.evidenceIds)return null;
 const directory=nodeDirectory(knowledgeDb),views=result.frame?.views?.length?result.frame.views:(result.frame?[result.frame]:[]);
 const inputs=views.map((v,index)=>({index,source:v.source,observedAt:v.observedAt,...(v.region?.normalized?{region:v.region.normalized}:{})}));
 const items=[],seen=new Set(),comparisons=new Map();
 const binding=(subject,attribute,item)=>{
  const node=directory(subject);if(!node)return;
  item.requestedNode=node;
  if(typeof attribute!=='string'||!attribute.trim()||typeof readProperty!=='function')return;
  const key=JSON.stringify([node.id,attribute]);
  if(!comparisons.has(key))comparisons.set(key,Promise.resolve().then(()=>readProperty(node.id,attribute)).catch(()=>null));
  item.comparisonKey=key;
 };
 const image=(q,id)=>result.targetObservations?.[id]?.imageIndex??q?.imageIndex??(views.length===1?0:undefined);
 for(const pair of pairs||[]){
  const visibility=result.answers[pair.visibility],box=result.answers[pair.boxId],ids=[result.evidenceIds[pair.visibility],result.evidenceIds[pair.boxId]];
  if(!visibility||!box||!ids.every(exactRef))return null;
  seen.add(pair.visibility);seen.add(pair.boxId);
  const item={id:pair.boxId,type:'locate',subject:pair.subject,imageIndex:image(pair,pair.boxId),visibility:answer(visibility),box:answer(box),evidenceIds:ids};
  binding(pair.subject,undefined,item);
  const estimate=positionEstimates?.get(pair.boxId)||positionEstimates?.get(ids[1]);
  if(estimate?.method)item.position={method:estimate.method,radius:estimate.radius,radiusDescription:estimate.radiusDescription,provisional:estimate.provisional,identityVerified:estimate.identityVerified,...(estimate.pin?.args?{pin:{tool:estimate.pin.tool,args:estimate.pin.args}}:{})};
  items.push(item);
 }
 for(const q of questions||[]){
  if(seen.has(q.id))continue;
  const raw=result.answers[q.id],ref=result.evidenceIds[q.id];
  if(!raw||!exactRef(ref))return null;
  seen.add(q.id);
  const item={id:q.id,type:q.type,subject:q.subject,attribute:q.attribute,imageIndex:image(q,q.id),answer:answer(raw),evidenceIds:[ref]};
  binding(q.subject,q.type==='box'?undefined:q.attribute,item);
  items.push(item);
 }
 if(!items.length||Object.keys(result.answers).some(k=>!seen.has(k)))return null;
 const resolved=new Map(await Promise.all([...comparisons.entries()].map(async([key,value])=>[key,await value])));
 for(const item of items){
  if(!item.comparisonKey)continue;
  const detail=resolved.get(item.comparisonKey);delete item.comparisonKey;
  if(detail?.status!=='ok')continue;
  const props=latestProperties(detail),key=Object.keys(props).find(k=>norm(k)===norm(item.attribute));
  if(key)item.currentProperty={predicate:key,...props[key]};
 }
 return {status:result.status,persisted:true,model:result.model,senseRequestId:result.sensoryReceipt?.senseRequestId,inputs,observations:items,
  note:'Typed observations only. Exact evidenceIds cite the original decision. requestedNode is an exact graph name/ID requested by the question, not visual identity verification. currentProperty is an existing canonical comparator, not an automatic update; use trigraph_update when evidence supports a change. Complete distributions, original geometry and other detail remain in fullRead.'};
}
module.exports={compact,answer};