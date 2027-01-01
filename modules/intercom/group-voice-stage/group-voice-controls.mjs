const exact=t=>String(t??'').toLowerCase().trim().replace(/[.!?,]+/g,' ').replace(/\s+/g,' ').trim();
const clean=t=>typeof t==='string'?t.replace(/[\u0000-\u001f\u007f]/g,' ').trim().slice(0,96):'';
export function spokenDecisionDetail(text){
 const t=exact(text);
 if(/^(?:yes|yeah|yep)(?: (?:yes|yeah|yep|please)){0,3}$/.test(t)||['sure','answer','answer call','answer the call','accept','accept call','accept the call','let them join'].includes(t))return {decision:'accept',utterance:'yes'};
 if(/^(?:no|nope)(?: (?:no|nope)){0,3}$/.test(t)||['no thanks','no thank you','dismiss','dismiss call','dismiss the call','decline','decline call','decline the call','reject','reject the call'].includes(t))return {decision:'decline',utterance:'no'};
 if(/^(?:(?:no|decline|reject)(?: thanks)? )?(?:i(?:'m| am) )?busy(?: right now)?$/.test(t))return {decision:'decline',declineReason:'Busy',utterance:'busy'};
 if(/^(?:(?:no|decline|reject) )?(?:please )?(?:call again|try again|call back)(?: with)? video$/.test(t))return {decision:'decline',declineReason:'Please call again with video',requestAgainWithVideo:true,utterance:'call again with video'};
 return null;
}
export function incomingIntercomCue(r,rows=[]){
 const caller=clean(r.callerName)||'Guest',link=clean(r.publicLinkLabel),kind=r.kind==='video'?'video':'audio',another=rows.some(x=>x.state==='accepted');
 if(r.publicCaller===true)return (another?'Another ':'Incoming ')+kind+' intercom request from '+caller+(link?' via '+link:'')+'. Would you like to '+(another?'let them join?':'pick up?');
 return 'Incoming '+(r.kind==='video'?'video intercom':'intercom')+' from '+caller+'. Would you like to pick up?';
}
export function decisionPayload(r,d){
 const out={callId:r.id,decision:d.decision==='decline'?'reject':'accept',allowGuestVideo:r.kind==='video'&&d.decision==='accept'};
 if(d.decision==='decline'&&d.declineReason)out.declineReason=d.declineReason;
 if(d.decision==='decline'&&d.requestAgainWithVideo===true&&r.kind==='audio'&&r.canRequestAgainWithVideo===true)out.requestAgainWithVideo=true;
 return out;
}
const validRow=r=>r?.state==='accepted'&&typeof r.id==='string'&&typeof r.sessionId==='string'&&typeof r.participantId==='string'&&Number.isSafeInteger(r.rosterRevision)&&r.rosterRevision>=0;
const canonical=t=>String(t??'').toLocaleLowerCase().trim().replace(/\s+/g,' ');
export function parseGroupVoiceIntent(text){
 let t=String(text??'').trim().replace(/^hey[\s,!.?-]+jarvis\b[\s,!.?-]*/i,'').replace(/[.!?]+$/,'').trim();
 if(/^(?:end|hang up)(?: the)? (?:whole |entire |group )?(?:intercom|call|intercom call)$/i.test(t)||/^hang up (?:on )?everyone$/i.test(t))return {action:'end',explicit:true};
 const m=/^(mute|unmute|remove|kick)\s+(.+?)$/i.exec(t);if(!m)return null;let name=m[2],explicit=false;
 const suffix=/\s+(?:from|in|on)\s+(?:the\s+)?(?:intercom(?:\s+call)?|group call|call)$/i;
 if(suffix.test(name)){explicit=true;name=name.replace(suffix,'').trim()}
 if(!name||name.length>200)return null;
 return {action:m[1].toLowerCase()==='kick'?'remove':m[1].toLowerCase(),target:name,explicit};
}
function targets(rows,target){
 const q=canonical(target);return rows.filter(r=>canonical(r.callerName)===q||(r.publicLinkLabel&&canonical(r.callerName+' from '+r.publicLinkLabel)===q)||(r.publicLinkLabel&&canonical(r.callerName+' via '+r.publicLinkLabel)===q));
}
const answer=speech=>({speech,endSession:false});
export function createGroupIntercomVoice({list,act,announce}){
 if(typeof list!=='function'||typeof act!=='function')throw Error('Existing owner intercom authority required');
 return async function handle({text,active=()=>true}){
  const intent=parseGroupVoiceIntent(text);if(!intent||!active())return null;
  let status;try{status=await list()}catch{return intent.explicit?answer('Intercom is unavailable right now.'):null}
  if(!active())return null;
  const rows=(Array.isArray(status)?status:status?.rows||[]).filter(validRow),controls=Array.isArray(status)?{}:status?.controls||{};
  if(!rows.length)return intent.explicit?answer('There is no active intercom call.'):null;
  let row;
  if(intent.action==='end'){const sessions=[...new Set(rows.map(r=>r.sessionId))];if(sessions.length!==1)return answer('There is more than one active call. Which call should I end?');row=rows[0]}
  else{const matched=targets(rows,intent.target);if(!matched.length)return intent.explicit?answer('I could not find that guest in the call.'):null;if(matched.length>1)return answer('More than one guest has that name. Please include their link name.');row=matched[0]}
  const op=intent.action,muting=op==='mute'||op==='unmute';
  if(muting&&controls.mute!==true)return answer('Guest mute is not available on this call.');
  if(op==='remove'&&controls.kick!==true||op==='end'&&controls.end!==true)return answer('That intercom control is unavailable.');
  const name=clean(row.callerName)||'the guest',speech=op==='end'?'I will end the whole intercom call.':op==='remove'?'I will remove '+name+' from the call.':'I will '+op+' '+name+'.';
  if(typeof announce==='function'){let spoken;try{spoken=await announce({text:speech,active})}catch{}if(!active()||spoken?.state!=='delivered')return answer('I could not confirm the announcement, so I did not change the call.')}
  if(!active())return null;
  // Announcement may take time. Re-read the authenticated roster before action.
  let fresh;try{fresh=await list()}catch{return answer('The call status is unavailable.')}
  if(!active())return null;
  const next=(Array.isArray(fresh)?fresh:fresh?.rows||[]).filter(validRow).find(r=>r.id===row.id&&r.sessionId===row.sessionId&&r.participantId===row.participantId&&r.rosterRevision===row.rosterRevision);
  if(!next)return answer('The call changed. Please ask again.');
  if(muting&&fresh?.controls?.mute!==true)return answer('Guest mute is not available on this call.');
  if(op==='remove'&&fresh?.controls?.kick!==true||op==='end'&&fresh?.controls?.end!==true)return answer('That intercom control is unavailable.');
  const req={callId:row.id,sessionId:row.sessionId,rosterRevision:row.rosterRevision,...(op==='end'?{}:{participantId:row.participantId}),...(muting?{muted:op==='mute'}:{})};
  let receipt;try{receipt=await act(op,req)}catch{return answer('The call changed or the action was not confirmed.')}
  if(!active())return null;
  if(muting)return receipt?.moderationConfirmed===true&&(receipt.moderatedMuted===(op==='mute')||receipt.participants?.some(p=>p.participantId===row.participantId&&p.moderatedMuted===(op==='mute')))?answer(name+(op==='mute'?' is muted.':' can unmute their microphone.')):answer('The microphone change was not confirmed.');
  if(op==='remove')return ['ended','removed'].includes(receipt?.state)&&receipt?.closeConfirmed!==false?answer(name+' was removed from the call.'):answer('Removing the guest was not confirmed.');
  return ['ended','closed'].includes(receipt?.state)&&receipt?.closeConfirmed!==false?answer('The intercom call has ended.'):answer('Ending the call was not confirmed.');
 }
}
