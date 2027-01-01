// Narrow local Station controls reuse exact paired owner provider. Group
// controls are not exposed unless the active host explicitly proves support.
const textId=x=>typeof x==='string'&&x.length>0&&x.length<=200;
const keys=(x,allowed)=>Object.keys(x).every(k=>allowed.includes(k));
function inputValid(x){if(!x||typeof x!=='object'||Array.isArray(x))return false;if(x.action==='list')return Object.keys(x).length===1;
 if(!textId(x.id))return false;if(x.action==='kick')return keys(x,['action','id','participantId'])&&textId(x.participantId);if(x.action==='moderate')return keys(x,['action','id','participantId','muted'])&&textId(x.participantId)&&typeof x.muted==='boolean';if(x.action==='end')return keys(x,['action','id']);
 return x.action==='decision'&&keys(x,['action','id','decision','allowGuestVideo','declineReason','requestAgainWithVideo'])&&['accept','reject'].includes(x.decision)&&(x.allowGuestVideo===undefined||typeof x.allowGuestVideo==='boolean')&&(x.declineReason===undefined||typeof x.declineReason==='string'&&x.declineReason.trim().length<=240&&!/[\u0000-\u001f\u007f]/.test(x.declineReason))&&(x.requestAgainWithVideo===undefined||typeof x.requestAgainWithVideo==='boolean')&&(x.decision==='accept'?(x.declineReason===undefined&&x.requestAgainWithVideo===undefined):x.allowGuestVideo===undefined)}
const namedPublicLink=r=>r.publicCaller===true&&typeof r.publicLinkLabel==="string"&&r.publicLinkLabel.trim()?{publicCaller:true,publicLinkLabel:r.publicLinkLabel.trim()}:r.publicCaller===true?{publicCaller:true}:{};
const rowView=r=>({id:r.id,kind:r.kind==='video'?'video':'audio',callerName:typeof r.callerName==='string'?r.callerName:'',...(typeof r.participantId==='string'?{participantId:r.participantId}:{}),state:r.state,moderatedMuted:r.moderatedMuted===true,publicCaller:r.publicCaller===true,...namedPublicLink(r),videoRequired:r.videoRequired===true,canRequestAgainWithVideo:r.canRequestAgainWithVideo===true});
const controlsOf=host=>host?.groupControls?.group===true?{group:true,declineReason:host.groupControls.declineReason===true,requestAgainWithVideo:host.groupControls.requestAgainWithVideo===true,kick:host.groupControls.kick===true,end:host.groupControls.end===true,mute:host.groupControls.mute===true}:null;
export function createStationIntercomBridge({provide,active}){
 return async input=>{
  if(!inputValid(input)||typeof active!=='function'||!active())throw Error('Housebot unavailable');
  const ctx={active:()=>active()===true},rows=await provide({op:'intercom.owner.list',input:{}},ctx),host=await provide({op:'intercom.owner.host.status',input:{}},ctx);if(!active()||!Array.isArray(rows))throw Error('Housebot unavailable');const ready=host?.ready===true&&host?.phase!=='unavailable',controls=controlsOf(host);
  if(input.action==='list'){const pending=rows.filter(r=>r.state==='requested');if(!controls)return{ready,pending:pending.map(r=>({id:r.id,kind:r.kind==='video'?'video':'audio',callerName:typeof r.callerName==='string'?r.callerName:'',...namedPublicLink(r)}))};return{ready,pending:pending.map(rowView),active:rows.filter(r=>r.state==='accepted').map(rowView),controls}}
  if(input.action==='decision'){
   const row=rows.find(x=>x.id===input.id&&x.state==='requested');if(!row)return{state:'no-longer-pending'};if(input.decision==='accept'&&!ready)throw Error('Room display unavailable');const extra=input.allowGuestVideo!==undefined||input.declineReason!==undefined||input.requestAgainWithVideo!==undefined;if(extra&&!controls)throw Error('Group controls unavailable');
   if(input.declineReason!==undefined&&!controls?.declineReason||input.requestAgainWithVideo===true&&(!controls?.requestAgainWithVideo||row.canRequestAgainWithVideo!==true||row.kind!=='audio'))throw Error('Unverified decline option');
   const wantsVideo=input.decision==='accept'&&row.kind==='video'&&input.allowGuestVideo!==false;if(row.videoRequired===true&&input.decision==='accept'&&!wantsVideo)throw Error('Video caller requires video');
   const result=await provide({op:'intercom.owner.decision',input:{callId:row.id,decision:input.decision,allowGuestVideo:wantsVideo,...(input.declineReason?{declineReason:input.declineReason.trim()}:{}),...(input.requestAgainWithVideo===true?{requestAgainWithVideo:true}:{})}},ctx);if(!active())throw Error('Housebot unavailable');return{state:result.state}
  }
  const row=rows.find(x=>x.id===input.id&&x.state==='accepted');if(!row)return{state:'no-longer-active'};
  if(input.action==='kick'&&controls?.kick===true&&row.participantId===input.participantId){const result=await provide({op:'intercom.owner.kick',input:{callId:row.id,participantId:row.participantId}},ctx);if(!active())throw Error('Housebot unavailable');return{state:result.state}}
  if(input.action==='moderate'&&controls?.mute===true&&row.participantId===input.participantId){const result=await provide({op:'intercom.owner.moderate',input:{callId:row.id,participantId:row.participantId,muted:input.muted}},ctx);if(!active()||result.moderatedMuted!==input.muted)throw Error('Moderation unconfirmed');return{state:result.state,moderatedMuted:result.moderatedMuted}}
  if(input.action==='end'&&controls?.end===true){const result=await provide({op:'intercom.owner.end',input:{callId:row.id}},ctx);if(!active())throw Error('Housebot unavailable');return{state:result.state}}
  throw Error('Invalid Station intercom request');
 };
}
