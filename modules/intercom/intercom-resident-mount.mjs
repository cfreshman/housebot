// All browser modules resolve to the same local static directory. No CDN.
export async function mountEnrolledResidentIntercom({root,newClient,sdk,loadSdk}){
 const probe=newClient();try{
  const cfg=await probe.request('intercom.owner.config',{});if(!cfg.available||!cfg.output?.destinationId||!cfg.output?.referenceSourceId)return null;
  const [{mountResidentIntercom},{createIntercomPlaybackGraph}]=await Promise.all([import('./intercom-resident-console.candidate.mjs'),import('./intercom-playback-graph.mjs')]);
  const client=sdk??await loadSdk();
  return mountResidentIntercom({root,newClient,sdk:client,createPlaybackGraph:createIntercomPlaybackGraph,destinationId:cfg.output.destinationId,referenceSourceId:cfg.output.referenceSourceId,controlOnly:cfg.output.controlOnly===true});
 }finally{probe.close()}
}
