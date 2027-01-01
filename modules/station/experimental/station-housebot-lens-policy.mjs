import {readFile} from 'node:fs/promises';import {join} from 'node:path';
const modes=[3,0,4,2],rank=x=>modes.indexOf(Number(x));
const read=async p=>{try{return JSON.parse(await readFile(p,'utf8'))}catch{return null}};
export function lensEligibility(policy,enabled,runtime,source,epoch,now=Date.now(),visual=null){const p=policy?.sources?.[source],current=Number(epoch?.requestedMode),next=rank(current)<0?null:modes[rank(current)+1]??null,at=Date.parse(policy?.at),fresh=policy?.schema===1&&Number.isFinite(at)&&now-at>=-500&&now-at<=4000,desired=rank(p?.desiredRequestedMode),reason=typeof policy?.reason==='string'?policy.reason:null;let block=null;
 if(!fresh)block='Controller decision unavailable or stale';
 else if(!policy.apply||enabled?.enabled!==true||runtime?.ready!==true)block='Automatic lens control paused';
 else if(epoch?.phase!=='settled'||!p||Number(p.currentRequestedMode)!==current)block='Lens change pending';
 else if(!p.healthy)block='Source unhealthy';
 else if(!p.stable)block='Camera not stable';
 else if(!p.cacheUsable||!p.calibratedModes?.some(x=>Number(x)===next))block='Next lens calibration unavailable';
 else if(!p.canTighten)block='Controller stability or dwell hold';
 else if(!policy.occupancyFresh||policy.unresolvedEntry)block='Occupancy uncertain';
 else if(next===null||desired<rank(next))block='Controller currently holds this lens';
 const evidence=p?.currentInsideNextLensEvidence,observed=Date.parse(evidence?.observedAt);const currentFit=fresh&&epoch?.phase==='settled'&&Number(p?.currentRequestedMode)===current&&Number(p?.nextRequestedMode)===next&&evidence?.epoch===epoch?.epoch&&evidence?.boundaryReceiptSha256===visual?.boundaryReceiptSha256&&(evidence?.basis!=='actual-current-shared-world-body-projection'||evidence?.destinationRegistrationGeneration===visual?.registrationGeneration&&Array.isArray(evidence?.sourceObservationIds)&&evidence.sourceObservationIds.length>0&&Array.isArray(evidence?.supportingSources)&&evidence.supportingSources.length>0)&&Number.isFinite(observed)&&now-observed>=-250&&now-observed<=2500&&evidence?.poseCount>0&&typeof p?.currentInsideNextLens==='boolean'?p.currentInsideNextLens:null;return {currentInsideNextLens:currentFit,currentInsideNextLensObservedAt:currentFit===null?null:evidence.observedAt,currentInsideNextLensEvidence:currentFit===null?null:evidence,at:fresh?policy.at:null,current,next,desired:desired<0?null:modes[desired],eligible:!block,block,reason,expectedCount:policy?.expectedCount??null,visibleConfirmedCount:policy?.visibleConfirmedCount??null}}
export async function readLensPolicy(dir){const [policy,enabled,runtime]=await Promise.all([read(join(dir,'adaptive-lens-policy.json')),read(join(dir,'adaptive-lens-enabled.json')),read(join(dir,'calibration','lens-runtime-ready.json'))]);return {policy,enabled,runtime}}
