import {joinIntercom} from './intercom-browser.candidate.mjs';
import {createConnectedCue,connectedBeep} from './intercom-cues.mjs';
// Guest UI called only from accepted invite portal and explicit Call click.
// Request does not open microphone/camera; resident accept then explicit Join.
export async function mountGuestIntercom({root,sdk,signed,callerName,kind,existingCallId=null}){
 if(!root||!['audio','video'].includes(kind)||typeof signed!=='function')throw Error('Scoped guest call unavailable');
 const opened=existingCallId?{id:existingCallId}:await signed({action:'request',kind,callerName});let callId=opened.id,closed=false,media=null,accepted=null,timer=null,beepContext=null,serial=Promise.resolve();
 const status=document.createElement('p'),join=document.createElement('button'),end=document.createElement('button'),denoise=document.createElement('input'),label=document.createElement('label'),videos=document.createElement('div');
 status.textContent='Waiting for resident to accept';join.textContent='Join call';join.hidden=true;end.textContent='Cancel request';denoise.type='checkbox';label.append(denoise,document.createTextNode(' Ambient noise reduction'));label.hidden=true;root.append(status,label,join,end,videos);
 const queue=f=>{const p=serial.then(f);serial=p.catch(()=>{});return p};
 const stop=async()=>{const m=media;media=null;accepted=null;await m?.close();const ac=beepContext;beepContext=null;await ac?.close?.().catch(()=>{})};
 async function close(){if(closed)return;closed=true;clearInterval(timer);await stop();try{await signed({action:'end',callId})}catch{}status.textContent='Call ended';join.hidden=true;end.hidden=true;label.hidden=true}
 async function poll(){if(closed)return;const r=await signed({action:'status',callId});if(r.state==='accepted'){
  if(accepted&&r.epoch!==accepted.epoch){await stop();status.textContent='Call membership changed. Rejoin.'}
  if(!media){status.textContent='Resident accepted. Join when ready.';join.hidden=false;label.hidden=false;end.textContent='Hang up'}
 }else if(['declined','ended','close-unconfirmed'].includes(r.state)){await close();status.textContent=r.state==='declined'?'Resident declined':'Call ended'}}
 join.onclick=()=>void queue(async()=>{if(closed||media)return;join.disabled=true;try{beepContext=new AudioContext({sampleRate:48000});await beepContext.resume();const g=await signed({action:'grant',callId});if(!g.accepted||g.role!=='guest')throw Error('Accepted grant required');accepted=g;
  const active=()=>!closed&&accepted===g;const cue=createConnectedCue({active,play:()=>connectedBeep(beepContext,beepContext.destination,active)});
  media=await joinIntercom({sdk,grant:g,current:active,mode:'call-only',denoise:denoise.checked,video:kind==='video'&&g.videoAllowed===true,
   createCallMic:async c=>{const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:c.denoise===true,autoGainControl:false},video:false});if(!active()){stream.getTracks().forEach(t=>t.stop());throw Error('Call ended')}const track=stream.getAudioTracks()[0];return {track,sourceId:'guest-local-mic',sessionId:c.sessionId,epoch:c.epoch,policy:c.mode,release:()=>stream.getTracks().forEach(t=>t.stop())}},
   createGuestCamera:async()=>{const stream=await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:'user'}});if(!active()){stream.getTracks().forEach(t=>t.stop());throw Error('Call ended')}return {track:stream.getVideoTracks()[0],release:()=>stream.getTracks().forEach(t=>t.stop())}},
   attachCallAudio:({track})=>{const el=track.attach();el.autoplay=true;el.playsInline=true;root.append(el);void el.play().catch(()=>{});return()=>{track.detach(el);el.remove()}},
   attachGuestVideo:({track})=>{const el=track.attach();el.autoplay=true;el.playsInline=true;el.muted=true;videos.append(el);void el.play().catch(()=>{});return()=>{track.detach(el);el.remove()}},
   onReceipt:cue,refreshRoster:async()=>{const g=await signed({action:'grant',callId});return g.epoch===accepted?.epoch?g:null}
  });status.textContent='Connected';join.hidden=true;label.hidden=true
 }catch{await stop();status.textContent='Unable to join call';join.hidden=false}finally{join.disabled=false}});
 end.onclick=()=>void queue(close);timer=setInterval(()=>void queue(poll).catch(()=>close()),750);void queue(poll).catch(()=>close());
 return {close:()=>queue(close)};
}


