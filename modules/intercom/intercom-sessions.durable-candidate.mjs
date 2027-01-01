import {randomUUID,createHash} from 'node:crypto';
const digest=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex').slice(0,40);
const id=x=>typeof x==='string'&&x.length>0&&x.length<=160;
const safeURL=x=>{const u=new URL(x);if(u.protocol!=='wss:'&&!(u.protocol==='ws:'&&u.hostname==='127.0.0.1'))throw Error('Trusted WSS or isolated loopback required');return u.toString()};
// All mutations serialized around the resident's accepted call state. Callers
// inject the existing Guest-link authority, resident authority and owner-local
// LiveKit issuer/RoomService. No credentials are read or logged here.
export function createIntercomSessions({AccessToken,TrackSource,RoomService,apiKey,apiSecret,url,realm='housebot-intercom',authorizeGuest,authorizeResident,onEvent=()=>{},clock=Date.now,roomJournal=null}){
 if(typeof AccessToken!=='function'||TrackSource?.MICROPHONE===undefined||TrackSource?.CAMERA===undefined||typeof authorizeGuest!=='function'||typeof authorizeResident!=='function'||!RoomService)throw Error('Intercom authority and LiveKit services required');
 const endpoint=safeURL(url),requests=new Map(),sessions=new Map();let serial=Promise.resolve();
 const queue=fn=>{const x=serial.then(fn);serial=x.catch(()=>{});return x};
 const emit=(type,extra)=>onEvent({type,at:clock(),...extra});
 const audioRoom=s=>'hb-call-a-'+digest([realm,s.id,s.epoch]);
 const identity=(s,p,kind)=>'hb-'+digest([realm,s.id,s.epoch,p.id,kind]);
 const view=s=>({sessionId:s.id,epoch:s.epoch,state:s.state,residentId:s.residentId,participants:[...s.participants.values()].map(p=>({participantId:p.id,role:p.role,video:p.video,requestId:p.requestId??null}))});
 async function resident(a){if(!id(a)||!await authorizeResident(a))throw Error('Resident authorization required')}
 async function guest(a,linkId){if(!id(a)||!id(linkId)||!await authorizeGuest(a,linkId))throw Error('Guest link authorization required')}
 function participant(s,a){return [...s.participants.values()].find(p=>p.actor===a)}
 async function createAudio(s){const name=audioRoom(s);roomJournal?.intent({name,sessionId:s.id,epoch:s.epoch,residentId:s.residentId});await RoomService.createRoom({name});roomJournal?.opened(name);}
 async function deleteEpoch(s){const rooms=[audioRoom(s)];const out=await Promise.allSettled(rooms.map(room=>RoomService.deleteRoom(room)));for(let i=0;i<out.length;i++)if(out[i].status==='fulfilled')roomJournal?.closed(rooms[i]);return {rooms,confirmed:out.every(x=>x.status==='fulfilled')};}
 async function request({guestId,linkId,videoRequested=false}){return queue(async()=>{await guest(guestId,linkId);const r={id:randomUUID(),guestId,linkId,videoRequested:videoRequested===true,state:'pending',createdAt:clock(),sessionId:null};requests.set(r.id,r);emit('intercom-request',{requestId:r.id,guestId,videoRequested:r.videoRequested});return {requestId:r.id,state:r.state,videoRequested:r.videoRequested}})}
 async function reject({residentId,requestId}){return queue(async()=>{await resident(residentId);const r=requests.get(requestId);if(!r||r.state!=='pending')throw Error('Pending request unavailable');r.state='rejected';emit('intercom-rejected',{requestId});return {requestId,state:r.state}})}
 async function accept({residentId,requestId,sessionId=null,allowGuestVideo=false}){return queue(async()=>{
  await resident(residentId);const r=requests.get(requestId);if(!r||r.state!=='pending')throw Error('Pending request unavailable');await guest(r.guestId,r.linkId);
  let s=sessionId?sessions.get(sessionId):[...sessions.values()].find(x=>x.residentId===residentId&&x.state==='active');
  if(sessionId&&(!s||s.residentId!==residentId||s.state!=='active'))throw Error('Active resident call unavailable');
  const fresh=!s;if(fresh){s={id:randomUUID(),epoch:1,state:'creating',residentId,participants:new Map()};const host={id:randomUUID(),actor:residentId,role:'resident',video:false};s.participants.set(host.id,host);await createAudio(s);}
  if(participant(s,r.guestId))throw Error('Guest already accepted in this call');
  const p={id:randomUUID(),actor:r.guestId,role:'guest',video:r.videoRequested&&allowGuestVideo===true,requestId:r.id,linkId:r.linkId};
  s.participants.set(p.id,p);s.state='active';sessions.set(s.id,s);r.state='accepted';r.sessionId=s.id;
  emit('intercom-accepted',{requestId,sessionId:s.id,participantId:p.id,epoch:s.epoch,video:p.video});return view(s);
 })}
 async function status({actorId,requestId}){const r=requests.get(requestId);if(!r)throw Error('Request unavailable');if(r.guestId===actorId)await guest(actorId,r.linkId);else await resident(actorId);const s=r.sessionId?sessions.get(r.sessionId):null;return {requestId,state:r.state,session:s?view(s):null}}
 async function grant({actorId,sessionId}){return queue(async()=>{
  const s=sessions.get(sessionId),p=s&&participant(s,actorId);if(!s||s.state!=='active'||!p)throw Error('No accepted call admission');
  if(p.role==='resident')await resident(actorId);else await guest(actorId,p.linkId);
  const tokenFor=async(room,who,grant)=>{
   const t=new AccessToken(apiKey,apiSecret,{identity:who,ttl:'2m'});t.addGrant({roomJoin:true,room,canPublishData:false,...grant});return {room,identity:who,token:await t.toJwt(),url:endpoint};
  };
  const audio=await tokenFor(audioRoom(s),identity(s,p,'audio'),{canPublish:true,canSubscribe:true,canPublishSources:p.role==='guest'&&p.video?[TrackSource.MICROPHONE,TrackSource.CAMERA]:[TrackSource.MICROPHONE]});
  return {ok:true,type:'intercom-grant',sessionId:s.id,epoch:s.epoch,participantId:p.id,role:p.role,videoAllowed:p.role==='guest'&&p.video,accepted:true,audio,participants:view(s).participants.map(q=>({...q,identity:identity(s,s.participants.get(q.participantId),'audio')}))};
 })}
 async function leave({actorId,sessionId,participantId=null}){return queue(async()=>{
  const s=sessions.get(sessionId),actor=s&&participant(s,actorId);if(!s||s.state!=='active'||!actor)throw Error('Call unavailable');
  if(actor.role==='resident')await resident(actorId);else await guest(actorId,actor.linkId);
  const p=participantId?s.participants.get(participantId):actor;if(!p||p.id!==actor.id&&actor.role!=='resident')throw Error('Participant leave not authorized');
  // Explicit leave revokes old epoch for remaining host microphone. JWT expiry
  // alone cannot revoke an already issued token or prevent room auto-creation.
  s.state='closing-epoch';const oldEpoch=s.epoch;
  const old=await deleteEpoch(s);if(!old.confirmed){s.state='close-unconfirmed';emit('intercom-close-unconfirmed',{sessionId:s.id,epoch:oldEpoch});return {...view(s),closeConfirmed:false}}
  if(p.role==='resident'){for(const q of s.participants.values())if(q.requestId)requests.get(q.requestId).state='closed';s.participants.clear();s.state='closed';}
  else{s.participants.delete(p.id);if(p.requestId)requests.get(p.requestId).state='left';
   if([...s.participants.values()].some(q=>q.role==='guest')){s.epoch++;s.state='creating';await createAudio(s);s.state='active';}
   else{s.participants.clear();s.state='closed';}
  }
  emit('intercom-left',{sessionId:s.id,participantId:p.id,oldEpoch,epoch:s.epoch,state:s.state,closeConfirmed:true});return {...view(s),closeConfirmed:true};
 })}
  async function displayGrant({residentId,sessionId,destinationId,authorization}){
  return queue(async()=>{await resident(residentId);const s=sessions.get(sessionId);if(!s||s.state!=='active'||s.residentId!==residentId||!id(destinationId)||authorization?.destinationId!==destinationId||(!authorization.audio&&!authorization.video))throw Error('Exact accepted display required');
   const who='hb-display-'+digest([realm,s.id,s.epoch,destinationId]);const room=audioRoom(s);
   const t=new AccessToken(apiKey,apiSecret,{identity:who,ttl:'2m'});t.addGrant({roomJoin:true,room,canPublish:false,canSubscribe:true,canPublishData:false});
   return {ok:true,type:'intercom-display-grant',accepted:true,sessionId:s.id,epoch:s.epoch,destinationId,referenceSourceId:authorization.referenceSourceId??null,audio:authorization.audio===true,video:authorization.video===true,participants:view(s).participants.map(q=>({...q,identity:identity(s,s.participants.get(q.participantId),'audio')})),media:{room,identity:who,token:await t.toJwt(),url:endpoint}};
  })
 }
 return {request,reject,accept,status,grant,displayGrant,leave,snapshot:()=>[...sessions.values()].map(view)};
}
