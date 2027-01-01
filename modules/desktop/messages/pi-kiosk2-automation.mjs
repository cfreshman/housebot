import {join} from 'node:path';
import {mkdir} from 'node:fs/promises';
import {openGallery} from '../Kiosk-2/core.mjs';
import {createArtwork,publishArtwork,kiosk2ModelPolicy} from '../Kiosk-2/generator.mjs';
import {automationConversationIdentity,validateAutomationRunOptions} from '../control/automation-run-options.mjs';
import {scheduledAdmissions} from './pi-scheduled-admission.mjs';
// This is an actual owner-scheduled Turtle run, not a separate timer or a fake agent turn.
export async function runKiosk2Automation({profile,owner,db,run,instruction,lease,active,signal,observe,registerWrapUp,requestStop,gallery:providedGallery,create=createArtwork,publish=publishArtwork}){
 validateAutomationRunOptions({contextMode:'fresh',workMode:'kiosk2-artwork'},profile);
 if(run.agent!=='pi/'+profile.id||run.owner!==owner.device||!active())throw Error('Kiosk2 authority changed.');
 const conversation=automationConversationIdentity(profile,run.id,'fresh'),receipts=scheduledAdmissions(db);
 if(!receipts.reserve(owner.device,conversation,run.id,profile.id,run.id,'schedule'))throw Error('Duplicate scheduled admission.');
 const check=()=>{signal.throwIfAborted();if(!active())throw Error('Scheduled Kiosk2 run closed.')};
 try{
  check();receipts.state(owner.device,conversation,run.id,'admitted');
  observe?.({runMetadata:{model:kiosk2ModelPolicy.model,effort:kiosk2ModelPolicy.canvasEffort}});
  registerWrapUp?.(()=>{if(!active())return 'ended';observe?.({stage:'Wrap-up requested.'});requestStop();return 'delivered'});
  const gallery=providedGallery||await openGallery(),root=join(gallery.root,'generator-runs');await mkdir(root,{recursive:true});
  const phases={Concept:'Kiosk 2: Concept',Composition:'Kiosk 2: Composition',Canvas:'Kiosk 2: Canvas',Preview:'Kiosk 2: Preview'};
  let lastPhase='';
  const result=await create({lease,root,gallery,signal,runId:run.id,brief:instruction,progress:p=>{if(!active())return;const stage=phases[p.phase];if(stage&&stage!==lastPhase){lastPhase=stage;observe?.({stage,publicProgress:''});if(p.title)observe?.({text:p.title+'\n'})}const counts=p.promptProgress&&Number.isSafeInteger(p.promptProgress.processed)&&Number.isSafeInteger(p.promptProgress.total)?stage+': '+p.promptProgress.processed+'/'+p.promptProgress.total+' prompt tokens'+(Number.isFinite(p.timings?.predicted_n)?'; '+p.timings.predicted_n+' generated tokens':''):'';const thinking=typeof p.thinking==='string'?p.thinking:'';if(counts||thinking)observe?.({publicProgress:counts+(counts&&thinking?'\n':'')+thinking})}});
  check();const published=await publish({gallery,root,receipt:result,active,signal});check();
  receipts.state(owner.device,conversation,run.id,'settled');
  const answer='Published Kiosk 2 artwork: '+published.item.title+'. Source '+published.item.sourceSha256+'. Exact preview PNG '+published.previewFrameSha256+'.';
  observe?.({stage:'Kiosk 2: Published',text:answer+'\n',publicProgress:''});return {answer};
 }catch(e){receipts.state(owner.device,conversation,run.id,'uncertain');throw e}
}
