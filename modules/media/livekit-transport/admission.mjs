import {createHash} from 'node:crypto';
const ID=/^[a-zA-Z0-9._:-]{1,128}$/;
const roleSet=new Set(['camera-publish','surface-publish','camera-subscribe','surface-subscribe']);
/** Token issuance is invoked ONLY after existing paired E2E viewer admission. resolveGrant must look up live registry/ownership; never trust body ownership. */
export function createLiveKitAdmission({AccessToken,apiKey,apiSecret,url,resolveGrant,realm,ttl='5m'}){
 if(typeof AccessToken!=='function'||typeof resolveGrant!=='function'||!ID.test(realm))throw Error('Invalid owner-local issuer config');
 const endpoint=new URL(url); if(endpoint.protocol!=='wss:'&&!(endpoint.protocol==='ws:'&&endpoint.hostname==='127.0.0.1'))throw Error('Trusted WSS required');
 return async(viewerId,request)=>{
  if(!ID.test(viewerId)||!roleSet.has(request?.role)||!ID.test(request?.sourceId)||!ID.test(request?.epoch))throw Error('Invalid request');
  const g=await resolveGrant({viewerId,sourceId:request.sourceId,epoch:request.epoch,role:request.role});
  if(!g?.allowed||g.sourceId!==request.sourceId||g.epoch!==request.epoch||g.role!==request.role||!ID.test(g.scopeId))throw Error('Source access refused');
  const publish=request.role.endsWith('-publish'),kind=request.role.startsWith('camera')?'camera':'surface';
  const digest=s=>createHash('sha256').update(s).digest('hex').slice(0,40);
  // Per source/epoch room protects unrelated source grants. Registry IDs never become untrusted paths.
  const room='hb-'+digest(JSON.stringify([realm,g.scopeId,kind,g.sourceId,g.epoch]));
  const identity=(publish?'pub-':'sub-')+digest(JSON.stringify([viewerId,room]));
  const token=new AccessToken(apiKey,apiSecret,{identity,ttl});
  token.addGrant({roomJoin:true,room,canPublish:publish,canSubscribe:!publish,canPublishData:false,canPublishSources:publish?[kind==='camera'?'camera':'screen_share']:undefined});
  return {ok:true,type:'livekit-grant',room,url:endpoint.toString(),token:await token.toJwt(),identity,role:g.role,sourceId:g.sourceId,epoch:g.epoch,trackName:kind};
 };
}
