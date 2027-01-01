'use strict';
// Carry an unfinished choice across compaction. Reopen the agent's own
// measured regions, never a new view. Only the agent can choose to save.
const {DatabaseSync}=require('node:sqlite');
const path=require('node:path');
const {createHash}=require('node:crypto');
const {existsSync}=require('node:fs');
const hex=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s);
const hash=s=>createHash('sha256').update(JSON.stringify(s)).digest('hex');
const exposure=require('./cue-memory.cjs');
const directory=cfg=>path.resolve(path.dirname(cfg.knowledgeDb),'../question-loop-stage/procedures');
function surveys(knowledge,db,agent,named,used,scope){
 // A wide survey already produced boxes. A separate call to the locator
 // should not be required for the observation to survive compaction.
 const rows=knowledge.prepare(`SELECT d.source_id native,d.id canonical,d.observed_at measured,d.recorded_at filed,
    json_extract(d.metadata,'$.source') source,json_extract(d.metadata,'$.observedAt') observed,
    json_extract(d.metadata,'$.actorContext.run') run,
    json_extract(d.metadata,'$.decisionRayWitness.mapTransformSha256') map,
    json_extract(d.metadata,'$.sha256') raster,json_extract(d.metadata,'$.lensEpoch') epoch,
    json_extract(d.metadata,'$.question.subject') target
    FROM evidence d WHERE d.source_kind='decision_evidence' AND
      json_extract(d.metadata,'$.actorContext.kind')='scheduled' AND
      json_extract(d.metadata,'$.actorContext.agent')=? AND
      json_extract(d.metadata,'$.question.type')='box' AND
      (json_extract(d.metadata,'$.decisionRayWitness.alignment.verifiedSameView')=1 OR
       (json_extract(d.metadata,'$.mode')='stored reference image' AND
        json_extract(d.metadata,'$.decisionRayWitness') IS NULL))
    ORDER BY d.observed_at DESC,d.source_id`);
 const issued=new Map();
 for(const a of db.prepare("SELECT run,payload FROM action WHERE agent=? AND tool='ask_decision' AND json_extract(payload,'$.status')='model_hypothesis'").iterate(agent)){
   const d=JSON.parse(a.payload);if(d.agent!==agent||d.run!==a.run)continue;
   for(const id of d.evidenceIds||[])issued.set(id,d);
 }
 const subject=knowledge.prepare(`SELECT a.entity_id AS entity,e.label AS label,a.id assertion
    FROM assertion_evidence s JOIN assertion a ON a.id=s.assertion_id JOIN entity e ON e.id=a.entity_id
    WHERE s.evidence_id=? AND e.kind IN ('physical-entity','spatial-pin')
     AND a.semantics IN ('named-spatial-pin','model-consolidation-hypothesis')
     AND NOT EXISTS(SELECT 1 FROM claim_withdrawal w WHERE w.assertion_id=a.id)
     AND NOT EXISTS(SELECT 1 FROM claim_correction r WHERE r.prior_id=a.id)
     ORDER BY a.recorded_at DESC`);
 const found=[],wanted=new Set(scope);
 // Selection is a cheap index filter. The geometric reader below performs
 // the authoritative image, paired decision and current calibration checks.
 const positives=new Set();
 const voteKey=(event,source,stamp,target)=>JSON.stringify([event.eventId,source,stamp,target]);
 for(const vote of knowledge.prepare(`SELECT d.source_id native,d.metadata meta
    FROM evidence d JOIN assertion_evidence s ON s.evidence_id=d.id
      JOIN assertion a ON a.id=s.assertion_id
    WHERE d.source_kind='decision_evidence' AND a.semantics='frame-hypothesis'
      AND json_extract(d.metadata,'$.actorContext.agent')=?
      AND json_extract(d.metadata,'$.question.attribute')='Recognition and visible support'
      AND json_extract(a.value_json,'$.value') IN ('visible','standing','partial')`).iterate(agent)){
   const event=issued.get(vote.native);if(!event)continue;
   const meta=JSON.parse(vote.meta);
   if(meta.actorContext?.run!==event.run||meta.question.type!=='choice')continue;
   const used=meta.views?.length?meta.views:[meta];
   if(used.some(v=>!wanted.has(v.source))||meta.sources?.some(v=>!wanted.has(v)))continue;
   positives.add(voteKey(event,meta.targetSource||meta.source,meta.targetObservedAt||meta.observedAt,meta.question.subject));
 }
 // A history selection may carry only the exact frame address. Use a
 // matching survey as a candidate index, never as authority to place.
 // The native geometry reader revalidates receipt, clock, source, original
 // pixels, registration, lens and map before an estimate can be returned.
 const surveyMaps=new Map();
 const imageKey=(s,t,r,e)=>JSON.stringify([s,t,r,e]);
 for(const x of knowledge.prepare(`SELECT metadata FROM evidence
      WHERE source_kind='local-scene-description' AND json_extract(metadata,'$.requestMode')='current-stills'
      AND json_extract(metadata,'$.actorContext.kind')='scheduled'
      AND json_extract(metadata,'$.actorContext.agent')=?`).iterate(agent)){
   const f=JSON.parse(x.metadata).frame;
   if(!f?.views?.length||f.views.some(v=>!wanted.has(v.source)))continue;
   for(const v of f.views){
     const witness=v.decisionRayWitness;
     if(v.annotated||v.region||!hex(v.sha256)||!hex(witness?.mapTransformSha256)||
        !v.lensEpoch||witness.alignment?.verifiedSameView!==true)continue;
     const key=imageKey(v.source,v.observedAt,v.sha256,v.lensEpoch);
     if(!surveyMaps.has(key))surveyMaps.set(key,new Set());
     surveyMaps.get(key).add(witness.mapTransformSha256);
   }
 }
 for(const row of rows.iterate(agent)){
   if(!row.map){
      const candidates=surveyMaps.get(imageKey(row.source,row.observed,row.raster,row.epoch));
      if(candidates?.size!==1)continue;
      row.map=candidates.values().next().value;
   }
   const event=issued.get(row.native);
   if(!event||event.run!==row.run||!hex(row.map)||!wanted.has(row.source)||used.has(row.native))continue;
   if(!positives.has(voteKey(event,row.source,row.observed,row.target)))continue;
   const refs=subject.all(row.canonical);
   if(refs.length&&refs.every(v=>named.has(v.entity)))continue;
   const unplaced=refs.find(v=>!named.has(v.entity));
   const key=hash(['survey-region',agent,row.map,row.native])+':1';
   // Citation identifies the referring claim. It does not mean the
   // measured box is the whole named object or an individual in the group.
   const lead=unplaced?{entityId:unplaced.entity,name:unplaced.label,assertionId:unplaced.assertion}:null;
   found.push({key,ids:[row.native],operation:'survey',map:row.map,at:event.at,
      measuredAt:row.measured,citedBy:lead,source:row.source,surveyEvent:event.eventId,target:row.target});
 }
 return found;
}

function pending(cfg,agent){
 const file=path.join(directory(cfg),'procedures.sqlite');
 if(!agent||!existsSync(file))return [];
 const knowledge=new DatabaseSync(cfg.knowledgeDb,{readOnly:true});
 let db;
 try{
   db=new DatabaseSync(file,{readOnly:true});
   for(const c of [db,knowledge])c.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=250; BEGIN');
   const placed=new Set(),named=new Set();
   const anchors=knowledge.prepare(`SELECT entity_id AS subject,json_extract(value_json,'$.decisionEvidenceIds') AS ids
       FROM assertion WHERE semantics='named-spatial-pin'`);
   for(const x of anchors.iterate()){
     named.add(x.subject);for(const id of JSON.parse(x.ids||'[]'))placed.add(id);
   }
   const name=knowledge.prepare("SELECT label FROM entity WHERE id=? AND kind IN ('physical-entity','spatial-pin')");
   const target=knowledge.prepare(`SELECT metadata FROM evidence WHERE source_kind='decision_evidence'
      AND source_id IN (SELECT value FROM json_each(?)) AND json_extract(metadata,'$.actorContext.kind')='scheduled'
      AND json_extract(metadata,'$.actorContext.agent')=? AND json_extract(metadata,'$.question.type')='box'`);
   function fromOriginal(a){
     if(!cfg.authorizedSources?.length)return;
     const allowed=new Set(cfg.authorizedSources);
     const choices=target.all(JSON.stringify(a.evidenceIds),agent).map(choice=>JSON.parse(choice.metadata))
       .filter(v=>allowed.has(v.targetSource||v.source)&&
         !v.views?.some(x=>!allowed.has(x.source))&&!v.sources?.some(s=>!allowed.has(s))&&
         !v.audioCoverage&&!v.videoCoverage?.length);
     const inputSources=[...new Set(choices.map(v=>v.targetSource||v.source))];
     const targetDescriptions=choices.map(v=>v.question.subject).filter(Boolean);
     const v=choices.length===1&&choices[0];
     return {inputSources,targetDescriptions,
       ...(!a.entityIds?.length&&a.evidenceIds.length===1&&v&&!v.views?.length
         ?{target:v.question.subject,source:v.targetSource||v.source}:{})};
   }
   const statements=db.prepare(`SELECT payload FROM action WHERE agent=? AND tool='best_position_object'
         AND json_extract(payload,'$.status')='estimated' ORDER BY at DESC,rowid DESC`);
   const used=new Set(),found=[];
   for(const row of statements.iterate(agent)){
     const a=JSON.parse(row.payload);
     if(a.agent!==agent||!hex(a.mapTransformSha256)||!a.evidenceIds?.length||!a.evidenceIds.every(hex)||
        a.entityIds?.length>1||a.evidenceIds.some(k=>placed.has(k)))continue;
     const entityId=a.entityIds?.[0],title=entityId&&name.get(entityId)?.label;
     if(entityId&&(!title||named.has(entityId)))continue;
     const key=hash(['estimate',agent,a.mapTransformSha256,entityId||null,[...a.evidenceIds].sort()])+':1';
     if(used.has(key))continue;
     used.add(key);
     found.push({key,at:a.at,entityId,title,ids:a.evidenceIds,operation:a.operation,map:a.mapTransformSha256,...fromOriginal(a)});
   }
   // Keep direct requests first, then recently cited unplaced targets
   // and other receipts. Explicit pages cover every eligible selection.
   if(cfg.authorizedSources?.length){
     let pool;
     try{pool=surveys(knowledge,db,agent,named,new Set([...placed,...found.flatMap(x=>x.ids)]),cfg.authorizedSources)}
     catch{if(!found.length)throw Error('Measurement list unavailable');return found}
     const lead=[],tail=[],subjects=new Set();
     for(const row of pool){
       const id=row.citedBy?.entityId;
       if(id&&!subjects.has(id)){subjects.add(id);lead.push(row)}else tail.push(row);
     }
     found.push(...lead,...tail);
   }
   return found;
 }finally{db?.close();knowledge.close()}
}
function project(rows,report,scope,locator){
 const authorized=new Set(scope),items=[];
 for(const row of rows){
   if(!report.map||row.map!==report.map.mapTransformSha256)continue;
   const views=report.views.filter(v=>row.ids.includes(v.boxDecisionId));
   // Never reduce a two-view selection to a single view on permission loss.
   if(!views.length||views.some(v=>!authorized.has(v.source)||!Array.isArray(v.choiceInputs)||
      v.choiceInputs.some(s=>!authorized.has(s))))continue;
   const refs=new Set(views.flatMap(v=>[v.boxDecisionId,v.visibilityDecisionId]));
   if(!row.ids.every(id=>refs.has(id)))continue;
   if(views.length!==1){
     // The original comparison needs both views. Never manufacture a joint
     // estimate by comparing the independent rows in this batch.
     items.push({key:row.key,at:row.at,entityId:row.entityId,title:row.title,subjects:views.map(v=>v.askedAbout),
       sources:[...new Set(views.flatMap(v=>[v.source,...v.choiceInputs]))],
       check:{tool:'best_position_object',args:{description:row.title||views[0].askedAbout,
         decisionEvidenceIds:views.map(v=>v.boxDecisionId),...(row.entityId?{entityId:row.entityId}:{})}}});
     continue;
   }
   const v=views[0];
   const output=locator.present({...report,views,comparisons:[],unavailable:[]},
       {problems:[]},{entityId:row.entityId},'retained');
   const best=output.best;
   if(output.status!=='estimated'||!best||best.coversFloor||!best.pin?.args)continue;
   items.push({key:row.key,subject:v.askedAbout,at:row.at,observedAt:v.observedAt,source:v.source,
      ...(row.operation==='survey'?{origin:'registered survey',citedBy:row.citedBy}:{}),
      sources:output.sources,recognition:v.recognition,entity:row.title,method:best.method,
      recognitionScore:v.probabilities?.[v.recognition],predictedBoxIoU:v.modelPredictedIoU,
      visibleMatches:v.visibleMatches,opticalReceipt:v.opticalReceipt,parentPixels:v.parentPixelBounds,parentSize:v.parentSize,
      ...(v.forExtentClaim?.evidenceIds?.length===2&&v.forExtentClaim.evidenceIds[0]===v.visibilityDecisionId&&
        v.forExtentClaim.evidenceIds[1]===v.boxDecisionId&&hex(v.visibilityDecisionId)?{forExtentClaim:v.forExtentClaim}:{}),
      centerXYZ:best.centerXYZ,radius:best.radiusDescription||best.radius,assumption:best.assumption,
      ...(best.depthComparison?{depthDisagreement:{unit:best.depthComparison.unit,
          largestDepartureFrom:best.depthComparison.largestDepartureFrom,
          measurements:best.depthComparison.measurements}}:{}),
      issues:best.issues,provisional:true,pin:best.pin});
 }
 return items;
}
// Unnamed estimates can refer to an entity filed later on a new exposure.
// Keep that identity as an explicit possibility. Do not bind by overlap.
function identities(cfg,items,scope){
 if(!items.length)return;
 const names=require('./catalog-choices.cjs').identityIndex(cfg.knowledgeDb,scope);
 const byName=new Map();
 for(const item of items){
    if(!item.pin?.args||item.pin.args.entityId)continue;
    const match=names(item.subject);
    const hints=match.exactNameMatch?[match.exactNameMatch]:match.relatedNames||[];
    if(!hints.length)continue;
    item.checkIdentity=hints;
    for(const x of hints)if(x.hasPlacement)byName.set(x.entityId,x);
 }
 if(!byName.size||!cfg.evidenceDb)return;
 let db,history;
 try{
   db=new DatabaseSync(cfg.knowledgeDb,{readOnly:true});
   history=new DatabaseSync(cfg.evidenceDb,{readOnly:true});
   const lens=require(path.resolve(path.dirname(cfg.knowledgeDb),'../cognition/box-context.cjs'));
   const boxes=db.prepare(`SELECT a.id AS revision,d.source_id AS measurement
       FROM assertion a JOIN assertion_evidence s ON s.assertion_id=a.id JOIN evidence d ON d.id=s.evidence_id
       WHERE a.entity_id=? AND a.semantics='named-spatial-pin' AND d.source_kind='decision_evidence'
       AND NOT EXISTS(SELECT 1 FROM relation r WHERE r.kind='revises-spatial-pin' AND r.target_id=a.id)`);
   const sample=history.prepare('SELECT receipt FROM decision_evidence WHERE id=?');
   function area(id){
     const raw=sample.get(id)?.receipt;
     if(!raw)return;
     const found=lens.footprint(JSON.parse(raw));
     if(found&&scope.includes(found.source))return found;
   }
   for(const item of items){
     if(!item.checkIdentity)continue;
     const box=area(item.pin.args.decisionEvidenceIds[0]);if(!box)continue;
     for(const hint of item.checkIdentity){
       if(!hint.hasPlacement)continue;
       for(const row of boxes.all(hint.entityId)){
         const other=area(row.measurement);
         const ratio=lens.coverage(other,box)??lens.coverage(box,other);
         if(!(ratio>0)||ratio<(hint.overlap?.boxIoU||0))continue;
         hint.overlap={revisionId:row.revision,observedAt:other.at,boxIoU:+ratio.toFixed(4)};
       }
     }
   }
 }finally{history?.close();db?.close()}
}
// Make room on the first page for both exploration and existing gaps.
// Ranking never assigns an identity. Every input row remains pageable and
// goes through the usual exact geometry, input-scope and placement checks.
function order(rows,match){
 const subjects=new Set(),known=[],unfamiliar=[],repeat=[],placed=[];
 for(const row of rows){
   const bound=row.entityId||row.citedBy?.entityId;
   let key=bound,queue=known;
   if(!key&&row.target){
     const guess=match(row.target)||{};
     const hits=guess.exactNameMatch?[guess.exactNameMatch]:guess.relatedNames||[];
     const unplaced=hits.filter(x=>!x.hasPlacement);
     if(hits.length&&!unplaced.length)queue=placed;
     else if(!hits.length)queue=unfamiliar;
     key=unplaced.length===1?unplaced[0].entityId:
       JSON.stringify(['wording',row.source,row.target.normalize('NFKC').toLowerCase().trim()]);
   }
   if(key&&subjects.has(key))repeat.push(row);
   else{
     if(key)subjects.add(key);
     queue.push(row);
   }
 }
 // Include a recognized target from a named gap and then a target not
 // matched by name. Do not discard a remeasurement or a possible alias.
 const first=[];
 for(let i=0;i<Math.max(known.length,unfamiliar.length);i++){
   if(known[i])first.push(known[i]);
   if(unfamiliar[i])first.push(unfamiliar[i]);
 }
 return [...first,...placed,...repeat];
}
function diversity(cfg,rows,scope){
 if(rows.length<2)return rows;
 try{return order(rows,require('./catalog-choices.cjs').identityIndex(cfg.knowledgeDb,scope))}
 catch{return rows}
}
// A pair of different names may refer to nearly the same patch. Compare
// parent pixels only for the same verified source, frame hash and raster.
function intersections(items,views){
 const byId=new Map(views.map(v=>[v.boxDecisionId,v]));
 const areas=items.map((x,index)=>{
   const ids=x.pin?.args?.decisionEvidenceIds;
   if(ids?.length!==1)return;
   const v=byId.get(ids[0]),p=v?.parentPixelBounds,d=v?.parentSize;
   if(!hex(v?.parentHash)||!v.source||!v.observedAt||!Array.isArray(p)||p.length!==4||
      !p.every(Number.isSafeInteger)||!Array.isArray(d)||d.length!==2||!d.every(Number.isSafeInteger)||
      p[0]<0||p[1]<0||p[0]>=p[2]||p[1]>=p[3]||p[2]>d[0]||p[3]>d[1])return;
   return {frame:JSON.stringify([v.source,v.observedAt,v.parentHash,...d]),p,index,area:(p[2]-p[0])*(p[3]-p[1])};
 }).filter(Boolean);
 for(const a of areas){
   let top=0,link;
   for(const b of areas){
     if(a===b||a.frame!==b.frame)continue;
     const [x,y,r,t]=a.p,[i,j,u,v]=b.p;
     const shared=Math.max(0,Math.min(r,u)-Math.max(x,i))*Math.max(0,Math.min(t,v)-Math.max(y,j));
     if(!shared)continue;
     const iou=shared/(a.area+b.area-shared);
     if(iou>top){
       top=iou;
       link={otherIndex:b.index,boxIoU:+iou.toFixed(5),thisBoxFraction:+(shared/a.area).toFixed(5),
         otherBoxFraction:+(shared/b.area).toFixed(5)};
     }
   }
   if(link)items[a.index].overlapInPage=link;
 }
 return items;
}
function orientation(rows){
 // An inventory reminder is a snapshot, not a cursor through every older
 // copy of the same measurement. Explicit history stays fully pageable.
 const latest=new Map(),subjects=new Set();
 for(const x of rows){
    if(x.operation!=='survey')continue;
    if(!latest.has(x.source)||latest.get(x.source).measuredAt<x.measuredAt)latest.set(x.source,x);
 }
 return rows.filter(x=>{
   if(x.operation!=='survey')return true;
   if(!x.citedBy)return latest.get(x.source)?.surveyEvent===x.surveyEvent;
   const identity=JSON.stringify([x.citedBy.entityId,x.source]);
   if(subjects.has(identity))return false;
   subjects.add(identity);return true;
 });
}
function selectPending(rows,{entityId,evidenceId,source,query},seen){
 const words=(query??'').normalize('NFKC').toLowerCase().match(/[\p{L}\p{N}]+/gu)??[];
 return rows.filter(row=>!seen?.has(row.key)&&
   (!entityId||(row.entityId??row.citedBy?.entityId)===entityId)&&
   (!evidenceId||row.ids.includes(evidenceId))&&
   (!source||row.source===source||row.inputSources?.includes(source))&&
   (!words.length||[row.title,row.citedBy?.name,row.target,...(row.targetDescriptions??[])].some(label=>
      typeof label==='string'&&words.every(word=>label.normalize('NFKC').toLowerCase().includes(word)))));
}
async function read(cfg,agent,args,signal,seen,proposed){
 const fields=['kind','offset','limit','detail','entityId','evidenceId','source','query'];
 if(Object.keys(args).some(k=>!fields.includes(k)))throw Object.assign(Error('For position-estimates use entityId, evidenceId, source, query, detail, offset or limit.'),{code:'HOUSEBOT_QUERY_ERROR',reason:'wrong-fields'});
 if(args.source&&!cfg.authorizedSources?.includes(args.source))throw Object.assign(Error('The position-estimates source is unavailable in the current scope.'),{code:'HOUSEBOT_QUERY_ERROR',reason:'source-unavailable'});
 const locator=require('./best-position-object.cjs');
 const scope=cfg.authorizedSources,offset=args.offset??0,limit=args.limit??8;
 const choices=diversity(cfg,selectPending(proposed||pending(cfg,agent),args,seen),scope);
 const rows=choices.slice(offset,offset+limit);
 const ids=[...new Set(rows.flatMap(v=>v.ids))];
 const report=ids.length?await locator.geometry(cfg,{ids,cameras:scope,individual:true},signal):null;
 const items=report?project(rows,report,scope,locator):[];
 if(args.detail==='full')for(const item of items){
    const row=rows.find(x=>x.key===item.key);
    item.evidence={mapTransformSha256:row.map,checkedAt:row.at,
      measurements:row.ids.map(evidenceId=>({tool:'get_knowledge',args:{kind:'decision',evidenceId,detail:'full'}}))};
 }
 const stillPending=new Set(items.length?pending(cfg,agent).map(x=>x.key):[]);
 const result=items.filter(v=>stillPending.has(v.key));
 identities(cfg,result,scope);
 if(report)intersections(result,report.views);
 const neighbors=require('./position-neighbors.cjs');
 if(report)neighbors.attach(cfg,report.map,result,scope);
 const comparisonSources=neighbors.scope(result,scope);
 const hasMore=offset+limit<choices.length;
 return {status:'ok',kind:'position-estimates',result:result.map(({key,...v})=>v),
   sources:[...new Set([...result.flatMap(v=>v.sources),...comparisonSources])],offset,hasMore,
   ...(hasMore?{nextPage:{...args,kind:'position-estimates',offset:offset+limit,limit}}:{}),
   ...(result.some(x=>x.overlapInPage)?{overlapNote:'overlapInPage is the largest rectangle IoU with another item on this page from the exact same exposure. otherIndex is zero-based. Overlap cannot distinguish nearby objects, containment or competing labels by itself.'}:{}),
   meaning:'These exact boxes have no saved pin. Optical witnesses were rechecked. Different named gaps and unmatched target phrases are interleaved before possible repeats. Predicted box IoU estimates extent only. parentPixels is XYXY on parentSize. Cite both forExtentClaim.evidenceIds when using the recognition and rectangle together. Another observation may already have placed the same thing. A citation can concern a group or a neighbor. Compare checkIdentity before adding anything. Names and image overlap are hints. For estimates you accept, send pin.args to pin_spatial_thing, adding a name or existing entityId where missing. Use entries to save several. Skip a mismatch or a stronger existing location. Nothing was saved by this read.',
   ...(seen?{keys:result.map(v=>v.key)}:{})};
}
function create(cfg,agent){
 const seen=new Set(),presented=new Set();let busy=false;
 return async function offer(args,scope,signal){
   if(busy||args.kind!=='inventory'||args.offset||args.query||args.entityId||!scope.length)return;
   busy=true;
   try{
     const prior=exposure.prior(directory(cfg),agent);
     const allowed={...cfg,authorizedSources:scope};
     const rows=orientation(pending(allowed,agent));
     const seenKeys=new Set([...prior,...seen]);
     if(!rows.some(row=>!presented.has(row.key)&&!seenKeys.has(row.key)))return;
     const data=await read(allowed,agent,{},signal,seenKeys,rows);
     if(!data.result.length)return;
     const {keys,meaning,result,sources,overlapNote}=data;
     return {sources,keys,item:{optional:true,meaning,overlapNote,result,all:{tool:'get_knowledge',args:{kind:'position-estimates'}}},
        delivered(){for(const key of keys)seen.add(key);for(const row of rows)presented.add(row.key)}};
   }finally{busy=false}
 };
}
module.exports={pending,project,read,create,identities,orientation,order,diversity,intersections,selectPending};
