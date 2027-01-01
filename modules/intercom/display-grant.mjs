/** Exact target selection and real accepted session admission belong to owner
 * authority. No provider credentials in browser, no local capture scope. */
export function createDisplayGrantIssuer({AccessToken,apiKey,apiSecret,url,resolveAcceptedDisplay}){
 if(typeof resolveAcceptedDisplay!=='function'||typeof AccessToken!=='function')throw Error('Trusted display admission required');
 return async function grant({actorId,sessionId,destinationId}){
  const p=await resolveAcceptedDisplay({actorId,sessionId,destinationId});
  if(!p||p.accepted!==true||p.sessionId!==sessionId||p.destinationId!==destinationId||!p.room||!p.identity||!p.video&&!p.audio)throw Error('Display admission denied');
  const endpoint=new URL(url);if(endpoint.protocol!=='wss:'&&!(endpoint.protocol==='ws:'&&endpoint.hostname==='127.0.0.1'))throw Error('Trusted WSS required');
  const t=new AccessToken(apiKey,apiSecret,{identity:p.identity,ttl:'2m'});t.addGrant({roomJoin:true,room:p.room,canPublish:false,canSubscribe:true,canPublishData:false});
  return {ok:true,type:'intercom-display-grant',accepted:true,sessionId:p.sessionId,epoch:p.epoch,destinationId:p.destinationId,referenceSourceId:p.referenceSourceId??null,audio:p.audio===true,video:p.video===true,participants:p.participants,media:{room:p.room,identity:p.identity,token:await t.toJwt(),url:endpoint.href}}
 }
}
