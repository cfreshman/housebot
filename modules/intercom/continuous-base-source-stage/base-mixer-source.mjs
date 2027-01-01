/** Route binding over the existing base mixer. Source-only fixture adapter.
 * Production needs the existing owner-authenticated publisher/hub IPC mount
 * and a low-latency one-destination renderer lease. Group buffering is NOT
 * the final realtime call path.
 */
export function createBaseMixerSource({mixer,sourceRoutes,sourceId,streamId,epoch,route,clock}){
 if(!mixer||typeof mixer.push!=='function'||typeof mixer.discardSource!=='function'||!(sourceRoutes instanceof Map)||typeof sourceId!=='string'||typeof streamId!=='string'||!Number.isSafeInteger(epoch)||route?.mode!=='members'||!Array.isArray(route.deviceIds)||route.deviceIds.length!==1)throw Error('Explicit existing base route required');
 const routeKey=streamId,key=JSON.stringify([sourceId,routeKey]);if(sourceRoutes.has(key))throw Error('Base source already enrolled');
 sourceRoutes.set(key,{mode:'members',deviceIds:[...route.deviceIds]});
 let closed=false;
 return {write({sequence,captureTimeMs,rate,samples}){if(closed)return false;return mixer.push({kind:'local-origin',sourceId,streamId,epoch,sequence,captureTimeMs,rate,samples,sourceClass:'voice',routeKey},clock())},close(){if(closed)return;closed=true;mixer.discardSource({sourceId,streamId,epoch});sourceRoutes.delete(key)}};
}
