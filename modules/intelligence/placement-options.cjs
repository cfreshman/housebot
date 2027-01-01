'use strict';
const {DatabaseSync}=require('node:sqlite');
const {identityIndex}=require('./catalog-choices.cjs');

// Advice is read against the current ledger. A newer pin invalidates the
// corresponding action. Historical searches do not carry write suggestions.
function bind(rows,path,sources,historical){
 const selected=rows.filter(s=>s.feature==='linked-box'||s.feature==='changed-camera-projection');
 if(!selected.length)return rows;
 if(historical)return rows.map(s=>({...s,actions:(s.actions||[]).filter(a=>a.tool!=='pin_spatial_thing')}));
 let db;
 try{
   db=new DatabaseSync(path,{readOnly:true});
   db.exec('PRAGMA query_only=on; PRAGMA busy_timeout=0; BEGIN');
   const related=identityIndex(path,sources);
   const name=db.prepare("SELECT label FROM entity WHERE id=? AND kind IN ('physical-entity','spatial-pin')");
   const active=db.prepare(`SELECT a.id, json_extract(a.value_json,'$.mapTransformSha256') AS mapHash
     FROM assertion a WHERE a.entity_id=? AND a.semantics='named-spatial-pin'
       AND NOT EXISTS(SELECT 1 FROM relation r WHERE r.target_id=a.id AND r.kind='revises-spatial-pin')`);
   const anchor=db.prepare(`SELECT 1 FROM assertion WHERE id=? AND entity_id=? AND predicate='measured-map-anchor'
                    AND status='supported'`);
   const box=db.prepare(`SELECT 1 FROM evidence WHERE source_kind='decision_evidence' AND source_id=?
                    AND json_extract(metadata,'$.question.type')='box'
                    AND id IN (SELECT value FROM json_each(?))`);
   const link=db.prepare(`SELECT d.id evidenceId,json_extract(d.metadata,'$.question.subject') subject,
        json_extract(d.metadata,'$.source') source,json_extract(d.metadata,'$.observedAt') observedAt,
        coalesce(json_extract(d.metadata,'$.decisionRayWitness.mapTransformSha256'),
                 json_extract(d.metadata,'$.staticWorldProjection.mapTransformSha256')) AS mapHash,
        a.id assertionId
      FROM evidence d JOIN assertion_evidence ae ON ae.evidence_id=d.id JOIN assertion a ON a.id=ae.assertion_id
      WHERE d.source_kind='decision_evidence' AND d.source_id=? AND a.entity_id=?
        AND a.id IN (SELECT value FROM json_each(?))
        AND json_extract(d.metadata,'$.question.type')='box'
        AND NOT EXISTS(SELECT 1 FROM claim_withdrawal WHERE assertion_id=a.id)
        AND NOT EXISTS(SELECT 1 FROM claim_correction WHERE prior_id=a.id)`);
   for(const s of selected){
     const proposed=s.actions.find(x=>x.tool==='pin_spatial_thing')?.args;
     const entityId=proposed?.entityId||s.entityIds.find(id=>id.startsWith('entity:')||id.startsWith('pin:'));
     if(!entityId||!s.entityIds.includes(entityId))continue;
     const subject=name.get(entityId)?.label;
     if(!subject)continue;
     const pins=active.all(entityId);
     const context={subject,entityId,currentRevisionIds:pins.map(p=>p.id)};
     if(s.feature==='linked-box'){
       const {relatedNames,exactNameMatch}=related(subject,entityId);
       const alternatives=exactNameMatch?[exactNameMatch]:relatedNames;
       if(alternatives?.length)context.possibleExisting=alternatives;
       context.check='Confirm that the box depicts this subject. Similar names may be the same object or nearby ones. Keep a possible sighting if identity remains uncertain.';
       const h=s.hypothesis,b=h?.assumption;
       const endorsed=h?.associationAssessment==='target'&&proposed?.decisionEvidenceIds?.length===1&&
          proposed.decisionEvidenceIds[0]===h.decisionEvidenceId&&proposed.catalog?.method==='scan-landmarks';
       const source=endorsed&&link.get(h.decisionEvidenceId,entityId,JSON.stringify(s.assertionIds||[]));
       const fits=source&&s.evidenceIds?.includes(source.evidenceId)&&sources.includes(source.source)&&
          s.sources.includes(source.source)&&s.mapTransformSha256&&source.mapHash===s.mapTransformSha256&&
          source.subject===h.boxTarget&&subject===h.name;
       if(fits&&Array.isArray(b?.centerXYZ)&&b.centerXYZ.length===3&&b.centerXYZ.every(Number.isFinite)&&
          Array.isArray(b.range)&&b.range.length===2&&b.range.every(Number.isFinite)&&
          b.range[0]>=0&&b.range[1]>=b.range[0]&&Number.isSafeInteger(b.sampleCount)&&b.sampleCount>0){
         context.estimate={source:source.source,observedAt:source.observedAt,boxTarget:source.subject,
          assertionId:source.assertionId,method:'scan-landmarks',assumption:b.assumption,
          centerXYZ:b.centerXYZ,landmarkRange:b.range,sampleCount:b.sampleCount,
          units:'reconstruction units',basis:'Historical estimate in the referenced map. Spread is the range of candidate features. The box may include background.'};
       }
       if(pins.length||!fits){
         s.actions=s.actions.filter(x=>x.tool!=='pin_spatial_thing');
         context.status='Check current placement and cited subject before considering a new position.';
       }
     }else{
       const b=s.basis||{},point=b.measuredOutlineCenterInLaterView?.[0],bounds=b.laterBoxParentPixels;
       const [x,y]=point||[],[l,t,r,d]=bounds||[];
       const valid=[x,y,l,t,r,d].every(Number.isFinite)&&x>=l&&x<=r&&y>=t&&y<=d;
       const rev=b.originalGeometryRevision,alternative=b.alternateMapEntity;
       if(valid&&s.entityIds.includes(alternative)&&pins.length===1&&pins[0].id===rev&&
          pins[0].mapHash===s.mapTransformSha256&&s.mapTransformSha256===b.mapTransformSha256&&
          anchor.get(b.alternateMapAssertion,alternative)&&box.get(b.laterBoxDecisionId,JSON.stringify(s.evidenceIds))){
         context.check='Only revise if the earlier subject and the later box correspond to the same stationary feature. Keep other identities separate.';
         context.support={oldPointOutsidePx:b.earlierPointInLaterView.outsidePx,
           cameraSeparation:b.originSeparation,units:b.units,measuredCenterPx:point,laterBoxPx:bounds,
           laterBoxDecisionId:b.laterBoxDecisionId};
         s.actions.unshift({tool:'pin_spatial_thing',args:{entityId,mapEntity:alternative,revises:rev},
           condition:context.check});
       }
     }
     s.placement=context;
   }
   return rows;
 }finally{db?.close()}
}
module.exports={bind};
