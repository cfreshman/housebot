import {readFile} from 'node:fs/promises';
import {join} from 'node:path';
// Partial text is the actual cumulative hypothesis of the active decoder.
// It has no completed capture interval or waveform. Do not turn replay,
// silence, or an earlier turn into a live transcription.
export function projectHeardFeedback({heard,conversation,now=Date.now()}){
 if(!heard||typeof heard.text!=='string'||!Number.isFinite(heard.at)||heard.at>now+1000)return null;
 if(heard.partial===true){
  const current=conversation?.active===true&&['listening','thinking'].includes(conversation.phase)&&Number.isFinite(conversation.turnStartedAt)&&heard.at>=conversation.turnStartedAt;
  const sameContext=(heard.context==='intercom')===(conversation?.context==='intercom');
  if(!current||!sameContext||typeof heard.turn!=='string'||!/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(heard.turn)||!heard.text.trim())return null;
  return {text:heard.text,at:heard.at,turn:heard.turn,partial:true,context:heard.context==='intercom'?'intercom':null,points:[]};
 }
 if(!Number.isFinite(heard.startAt)||!Number.isFinite(heard.endAt)||heard.endAt<heard.startAt)return null;
 return {text:heard.text,at:heard.at,turn:typeof heard.turn==='string'?heard.turn:null,partial:false,context:heard.context==='intercom'?'intercom':null,startAt:heard.startAt,endAt:heard.endAt,points:(Array.isArray(heard.points)?heard.points:[]).filter(p=>Number.isFinite(p.at)&&Number.isFinite(p.rms)&&p.rms>=0&&p.rms<=32768&&p.at>=now-45000&&p.at<=now+1000)};
}
export function projectWakeFeedback({shadow,configured,conversation,activeConfig,mic,receiver,heard,now=Date.now()}){
 const recent=(t,limit=1800)=>Number.isFinite(t)&&t<=now+1000&&now-t<limit;
 if(configured?.mode==='housebot-numeric-shadow'){
  const fresh=shadow?.trialId===configured.trialId&&recent(shadow.observedAt);
  const score=fresh&&Number.isFinite(shadow.recentMax)?Math.max(0,Math.min(1,shadow.recentMax)):null;
  const last=Array.isArray(shadow?.events)?shadow.events.at(-1):null;
  return {mode:'test',phase:fresh?'listening':'off',at:fresh?shadow.observedAt:0,score,
    detectedAt:fresh&&recent(last?.at,5000)&&last.score>=1?last.at:0};
 }
 if(activeConfig?.active===true){
  const captureFresh=recent(mic?.at)&&recent(receiver?.at,15000)&&!['off','error','unavailable'].includes(receiver?.phase);
  const valid=conversation&&Number.isFinite(conversation.at)&&conversation.at<=now+1000;
  if(!captureFresh)return {mode:'conversation',phase:'off',at:0,detectedAt:0};
  const phase=valid&&['conversation-idle','idle','listening','thinking','speaking','waiting','off','error'].includes(conversation.phase)?conversation.phase:'idle';
  return {mode:'conversation',phase:phase==='waiting'&&conversation?.active!==true?'idle':phase,at:mic.at,
    detectedAt:conversation?.active===true&&recent(conversation.sessionStartedAt,5000)?conversation.sessionStartedAt:0,
    heard:projectHeardFeedback({heard,conversation,now})};
 }
 return null;
}
export async function readWakeFeedback(local,root){
 const read=async path=>{try{return JSON.parse((await readFile(path,'utf8')).replace(/^\uFEFF/,''))}catch{return null}};
 const [shadow,configured,conversation,activeConfig,mic,receiver,heard]=await Promise.all([
  read(join(root,'shadow-scores.json')),read(join(root,'shadow-test.json')),read(join(local,'housebot-conversation-status.json')),read(join(root,'conversation-active.json')),read(join(local,'jarvis-mic-level.json')),read(join(local,'jarvis-status.json')),read(join(local,'housebot-voice-heard.json'))]);
 return projectWakeFeedback({shadow,configured,conversation,activeConfig,mic,receiver,heard});
}