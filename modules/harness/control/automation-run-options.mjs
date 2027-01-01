// Only the encrypted owner definition selects the context and work runner.
export function automationRunOptions(payload={}){
 const contextMode=payload.contextMode??'shared',workMode=payload.workMode??'agent';
 if(!['shared','fresh'].includes(contextMode)||!['agent','kiosk2-artwork'].includes(workMode)||workMode==='kiosk2-artwork'&&contextMode!=='fresh')throw Error('Invalid automation context or work mode.');
 return {contextMode,workMode};
}
export function validateAutomationRunOptions(payload,profile){const chosen=automationRunOptions(payload);if(chosen.workMode==='kiosk2-artwork'&&!(profile?.runtime==='durable'&&profile.provider==='th-local-llama'&&profile.model==='glimmer'))throw Error('Kiosk 2 artwork uses the installed Glimmer Pi agent.');return chosen;}
export function automationConversationIdentity(profile,runId,contextMode='shared'){
 const identity=[profile.id,profile.provider,profile.model];
 if(contextMode==='fresh'){if(typeof runId!=='string'||!/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(runId))throw Error('Fresh context requires the exact scheduled run ID.');identity.push('automation',runId);}
 return JSON.stringify(identity);
}
