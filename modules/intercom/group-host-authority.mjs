const accepted=x=>x?.state==='accepted'&&typeof x.id==='string'&&typeof x.sessionId==='string'&&Number.isSafeInteger(x.epoch);
export function acceptedGroup(rows){
 const members=(Array.isArray(rows)?rows:[]).filter(accepted);
 if(!members.length)return null;
 const first=members[0];if(members.some(r=>r.sessionId!==first.sessionId||r.epoch!==first.epoch))throw Error('Multiple accepted host sessions');
 const ids=new Set();for(const r of members){if(typeof r.participantId!=='string'||!r.participantId||ids.has(r.participantId))throw Error('Exact accepted participant roster unavailable');ids.add(r.participantId)}
 const recordingParticipants=members.filter(r=>r.recordingAudio===true&&r.recordingDisclosure===true).map(r=>r.participantId).sort();
 const snapshot={mode:members.length>1?'group':'solo',participantIds:recordingParticipants};
 const key=JSON.stringify(members.map(r=>[r.id,r.participantId,r.kind,typeof r.callerName==='string'?r.callerName:'',r.recordingAudio===true,r.recordingDisclosure===true,r.moderatedMuted===true]).sort((a,b)=>a[0].localeCompare(b[0])));
 return {primary:first,members,recording:snapshot,key};
}
export function exactHostGrant(grant,group){
 if(!grant?.accepted||grant.role!=='resident'||grant.sessionId!==group.primary.sessionId||grant.epoch!==group.primary.epoch||!Array.isArray(grant.participants))return false;
 const guests=grant.participants.filter(p=>p.role==='guest').map(p=>p.participantId).sort();
 const expected=group.members.map(r=>r.participantId).sort();
 return guests.length===expected.length&&guests.every((x,i)=>x===expected[i]);
}
export function allowedRecordingStem(group,meta){
 return ['solo','group'].includes(group?.recording?.mode)&&group.recording.participantIds.includes(meta?.participantId)&&group.members.some(r=>r.participantId===meta.participantId&&r.moderatedMuted!==true)&&meta?.sessionId===group.primary.sessionId&&meta?.epoch===group.primary.epoch&&meta?.sourceRole==='accepted-remote-recording-stem'&&typeof meta.trackSid==='string'&&meta.trackSid.length>0&&Array.isArray(meta.tracks)&&meta.tracks.length===1&&meta.tracks[0].participantId===meta.participantId&&meta.tracks[0].trackSid===meta.trackSid;
}


