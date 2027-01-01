import { applyManagedFinal } from './output-ceiling.mjs';
// Wire carries native-final PCM only for managed renderer. External endpoint paths receive pre-final PCM.
// Scheduled reference is predicted, not physical; it may apply the external linear factor exactly once.
export function applyEndpointCeiling(preFinal,verified){
 if(!verified?.verified||!verified.applied)throw Error('no exact applied final gain receipt');
 const {adapter,gain,epoch,physicalUID,postGainReference}=verified.applied;
 const proof={adapter,gain,epoch,physicalUID,postGainReference,scope:'managed-output'};
 if(adapter==='managed-pcm-final'){
   const wire=applyManagedFinal(preFinal,verified.desired,'managed-prefinal');
   return {wire,scheduled:wire,proof:{...proof,wireStage:'final'}};
 }
 if(!['pipewire-linear','windows-shared-endpoint-db'].includes(adapter))throw Error('unsupported final adapter');
 const scheduled=Float32Array.from(preFinal,x=>x*gain);
 return {wire:preFinal,scheduled,proof:{...proof,wireStage:'pre-final',scheduledOnly:true}};
}
