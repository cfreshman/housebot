/**
 * Additive robotics action receipt, not a transport or a store.
 *
 * A command's lifecycle, native controller acknowledgement/readback, and
 * independently sensed physical effect are different facts. The adapter
 * supplies its existing request ID; a caller without one may generate it once
 * before dispatch. Keep the ID through subsequent receipt refinements.
 */
const phases=new Set(['requested','accepted','executing','completed','failed','unknown']);
const evidenceKinds=new Set(['none','configuration-write','controller-readback','endpoint-report','independent-sensor']);
export function actionResult({actionId,capability,operation,target,phase,requestedAtMs,reportedAtMs=Date.now(),
 evidenceKind='none',evidenceRefs=[],matched=null,physicalEffect='unknown',effectObservationIds=[]}){
 if(typeof actionId!=='string'||!actionId||typeof capability!=='string'||!capability||typeof operation!=='string'||!operation||!target||typeof target!=='object')throw Error('Action receipt requires actual action and target identities');
 if(!phases.has(phase)||!evidenceKinds.has(evidenceKind)||!Number.isSafeInteger(requestedAtMs)||!Number.isSafeInteger(reportedAtMs))throw Error('Invalid action receipt lifecycle');
 if(!Array.isArray(evidenceRefs)||!Array.isArray(effectObservationIds))throw Error('Action evidence references must be arrays');
 if(physicalEffect==='observed'&&(evidenceKind!=='independent-sensor'||!effectObservationIds.length))throw Error('Observed effect requires independent sensor evidence');
 if(!['unknown','observed'].includes(physicalEffect))throw Error('Invalid independently observed effect');
 return {actionId,capability,operation,target,phase,requestedAtMs,reportedAtMs,timeBasis:'adapter/receiver UTC wall clock, not physical effect time',
  evidence:{kind:evidenceKind,refs:evidenceRefs,matched},physicalEffect:{state:physicalEffect,observationIds:effectObservationIds}};
}
