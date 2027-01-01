export function hostMeetingRoster(grant,presentation){
 if(grant?.accepted!==true||grant.role!=='resident'||typeof grant.sessionId!=='string'||!Number.isSafeInteger(grant.epoch)||!Array.isArray(grant.participants))return null;
 const guests=grant.participants.filter(p=>p?.role==='guest'&&typeof p.participantId==='string'&&p.participantId);const ids=new Set(guests.map(p=>p.participantId));if(ids.size!==guests.length)return null;

 return {sessionId:grant.sessionId,epoch:grant.epoch,participantId:grant.participantId,participants:[{participantId:grant.participantId,role:'resident',video:false},...guests.map(p=>({participantId:p.participantId,role:'guest',video:p.video===true,moderatedMuted:p.moderatedMuted===true}))]};
}
