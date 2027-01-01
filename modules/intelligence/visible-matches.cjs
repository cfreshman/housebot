'use strict';
// One target per view. Count only what the judgment actually distinguished.
// Never add counts across cameras, infer presence from a forced Box or
// backfill a count into a prior question which only asked for a best match.
const single=new Set(['standing','visible','partial']);
function assessment(label,criteria){
 const assessed=!!criteria&&Object.hasOwn(criteria,'multiple');
 if(!assessed)return 'not-asked';
 if(label==='unseen')return 'zero';
 if(single.has(label))return 'one';
 return label==='multiple'?'multiple':'unclear';
}
function explain(label){
 if(label==='multiple')return 'Several matches were reported. Distinguish individual instances by feature or region before assigning identity or a location.';
 if(label==='unseen')return 'No match reported in the visible area. A forced rectangle cannot override this result.';
 return 'No individually resolved target. The rectangle alone is not evidence of presence.';
}
function extentWarning(score){
 if(!Number.isFinite(score)||score<0||score>0.1)return;
 return 'The model predicts very little overlap between this rectangle and the actual object. Recognition and location have separate evidence. A fitted scan point can still belong to a different surface.';
}
function describe(views){
 const matches=views.map(v=>({source:v.source,observedAt:v.observedAt,visibleMatches:v.visibleMatches||'not-asked'}));
 const many=matches.some(v=>v.visibleMatches==='multiple');
 const none=matches.length>0&&matches.every(v=>v.visibleMatches==='zero');
 return {matches,many,none};
}
function containments(rows){
 const evidence=[];
 for(const outer of rows){
   const a=outer.bounds;
   if(!a||!single.has(outer.appearance))continue;
   const inside=[];
   for(const inner of rows){
     if(inner===outer||inner.imageIndex!==outer.imageIndex||!inner.bounds||!single.has(inner.appearance))continue;
     const b=inner.bounds;
     if(a.left<=b.left&&a.top<=b.top&&a.right>=b.right&&a.bottom>=b.bottom&&
          (b.bottom-b.top)*(b.right-b.left)<(a.bottom-a.top)*(a.right-a.left))inside.push(inner.boxId);
   }
   if(inside.length)evidence.push({boxId:outer.boxId,containsOtherPredictions:inside,
     note:'These predicted rectangles are nested on the same input. Check whether the larger one describes a real container or includes unrelated surroundings.'});
 }
 return evidence;
}
function overlaps(rows,images){
 const valid=rows.filter(row=>{
   const view=images[row.imageIndex],box=row.bounds;
   return single.has(row.appearance)&&view?.sha256&&box&&
     [box.left,box.top,box.right,box.bottom].every(Number.isFinite)&&box.right>box.left&&box.bottom>box.top;
 });
 const strongest=new Map();
 function keep(row,other,iou,coverage,otherCoverage){
   if((strongest.get(row.boxId)?.boxIoU??0)>=iou)return;
   strongest.set(row.boxId,{boxId:row.boxId,otherBoxId:other.boxId,boxIoU:iou,coverage,otherCoverage});
 }
 for(const [index,row] of valid.entries()){
   const a=row.bounds,aArea=(a.right-a.left)*(a.bottom-a.top);
   for(const other of valid.slice(index+1)){
     if(row.imageIndex!==other.imageIndex)continue;
     const b=other.bounds;
     const shared=Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left))*
       Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
     if(!shared)continue;
     const bArea=(b.right-b.left)*(b.bottom-b.top),iou=shared/(aArea+bArea-shared);
     keep(row,other,iou,shared/aArea,shared/bArea);
     keep(other,row,iou,shared/bArea,shared/aArea);
   }
 }
 return [...strongest.values()].map(hint=>({...hint,boxIoU:+hint.boxIoU.toFixed(4),
   coverage:+hint.coverage.toFixed(4),otherCoverage:+hint.otherCoverage.toFixed(4)}));
}
module.exports={assessment,describe,explain,extentWarning,containments,overlaps};
