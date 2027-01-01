// Additive metadata projection in existing Station mic stream; numeric only.
// Stable internal source ID and selection generation survive label changes.
export function activeInput(packet){
 const x=packet?.activeInput;
 if(!x||typeof x.id!=='string'||!x.id||typeof x.name!=='string'||!x.name.trim()||typeof x.sourceEpoch!=='string'||!x.sourceEpoch||!Number.isSafeInteger(x.captureGeneration)||!Number.isSafeInteger(x.selectionGeneration)||!Number.isSafeInteger(x.first16)||x.sampleCount!==1280)return null;
 return {id:x.id,name:x.name,sourceEpoch:x.sourceEpoch,captureGeneration:x.captureGeneration,selectionGeneration:x.selectionGeneration,first16:x.first16,sampleCount:x.sampleCount};
}
export function projectSelectedPoint(packet,p){
 const x=activeInput(packet);if(!x)return null;
 const point={...p,activeInput:x,sourceBreak:packet.sourceBreak===true,voiceInputEligible:packet.voiceInputEligible===true};
 if(!point.voiceInputEligible){delete point.cleanRms;delete point.aecMode}
 return point;
}
// Existing plot can segment instead of joining across actual provider epochs.
export function sameSelectedGeneration(a,b){
 const x=a?.activeInput,y=b?.activeInput;
 return !!x&&!!y&&x.id===y.id&&x.sourceEpoch===y.sourceEpoch&&x.captureGeneration===y.captureGeneration&&x.selectionGeneration===y.selectionGeneration;
}

