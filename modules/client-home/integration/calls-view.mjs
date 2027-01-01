const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
const duration=ms=>{let s=Math.floor(Math.max(0,ms||0)/1000);const h=Math.floor(s/3600),m=Math.floor(s%3600/60);return (h?h+':':'')+(h?String(m).padStart(2,'0'):m)+':'+String(s%60).padStart(2,'0')};
const date=ms=>Number.isFinite(ms)?new Date(ms).toLocaleString():'Unknown time';
export function mountCalls(root,{request,newClient}){
 let closed=false,visible=true,generation=0,selected=null,offset=0,url=null,mediaClient=null,rows=[],cursor=null,loading=false;
 const list=el('div',null,'calls-list'),status=el('p','Loading calls','muted'),body=el('section',null,'calls-library'),detail=el('section',null,'calls-detail');detail.hidden=true;
 const more=el('button','Older calls','calls-more');more.hidden=true;
 const audio=el('audio');audio.controls=true;audio.preload='none';audio.style.width='100%';
 const seek=el('input');seek.type='range';seek.min='0';seek.max='0';seek.step='1';seek.setAttribute('aria-label','Call playback position');seek.style.width='100%';
 const pos=el('p','','muted'),gap=el('p','','muted'),loadingText=el('p','','muted'),modes=el('div',null,'controls');
 const title=el('h2'),meta=el('p','','muted'),back=el('button','Back to calls');
 let side='mix',pageLength=0,rangeEnd=0;
 const revoke=()=>{audio.pause();audio.removeAttribute('src');audio.load();if(url)URL.revokeObjectURL(url);url=null};
 const stop=()=>{generation++;revoke();mediaClient?.close?.();mediaClient=null;loadingText.textContent='';};
 const updatePosition=()=>{const t=Math.min(selected?.durationMs??0,offset+(Number.isFinite(audio.currentTime)?audio.currentTime*1000:0));seek.value=String(Math.floor(t/1000));pos.textContent=duration(t)+' / '+duration(selected?.durationMs)};
 async function loadAudio(at,{play=false}={}){
  if(closed||!visible||!selected?.recording)return;
  // The final position is the exclusive end of the recording. Reopen at
  // zero on a track switch or view restore there. Preserve any in-range seek.
  if(at>=selected.durationMs)at=0;
  const g=++generation;revoke();loadingText.textContent='Loading audio';gap.textContent='';
  try{
   mediaClient??=newClient?.()??{request};const row=selected,chosen=side;
   const result=await mediaClient.request('intercom.owner.calls.audio',{id:row.id,side:chosen,offsetMs:Math.floor(at),durationMs:30000});
   if(closed||!visible||g!==generation||row!==selected)return;
   if(result.kind!=='call-audio-wav'||!(result.bytes instanceof Uint8Array)||!Number.isFinite(result.durationMs)||result.durationMs<=0)throw Error('Invalid recording');
   offset=result.offsetMs;pageLength=result.durationMs;rangeEnd=offset+pageLength;
   const cov=result.coverage||{};const relevant=chosen==='mix'?Object.keys(cov):[chosen];
   const gaps=relevant.filter(s=>cov[s]?.gapsMs?.length).map(s=>s==='room'?'Room':row.sides?.find(x=>x.side===s)?.label||'Guest');
   gap.textContent=gaps.length?gaps.join(' and ')+' audio has gaps in this part. Missing audio is silent.':'';
   url=URL.createObjectURL(new Blob([result.bytes],{type:'audio/wav'}));audio.src=url;loadingText.textContent='';updatePosition();
   if(play)try{await audio.play()}catch{loadingText.textContent='Tap play to continue.'}
  }catch{if(g===generation){mediaClient?.close?.();mediaClient=null;loadingText.textContent='Recording unavailable. Try again.'}}
 }
 let buttons={};
 function renderModes(r){
  modes.replaceChildren();buttons={};
  const items=r.group?[['mix',r.recordingScope==='partial-participants'?'Recorded tracks':'Everyone recorded'],...(r.sides||[]).map(x=>[x.side,x.label||x.side])]:[['mix','Both sides'],['room','Room'],['guest','Guest']];
  for(const [key,label]of items){const b=el('button',label);b.type='button';b.setAttribute('aria-pressed',String(key===side));b.disabled=key!=='mix'&&!r.sides?.some(x=>x.side===key&&x.samples>0);b.onclick=()=>{if(key===side)return;const at=offset+(Number.isFinite(audio.currentTime)?audio.currentTime*1000:0),play=!audio.paused;side=key;for(const [k,n]of Object.entries(buttons))n.setAttribute('aria-pressed',String(k===side));void loadAudio(at,{play})};buttons[key]=b;modes.append(b)}
 }
 audio.addEventListener('timeupdate',updatePosition);audio.addEventListener('ended',()=>{if(selected&&rangeEnd<selected.durationMs)void loadAudio(rangeEnd,{play:true})});
 seek.addEventListener('change',()=>void loadAudio(Math.min(Number(seek.value)*1000,Math.max(0,selected.durationMs-1)),{play:!audio.paused}));
 function open(r){stop();selected=r;offset=0;side='mix';renderModes(r);title.textContent=r.caller||'Guest';meta.textContent=date(r.connected)+' · '+(r.kind==='video'?'Video call':'Audio call')+' · '+duration(r.connectionMs??r.durationMs)+' connected'+(r.group?' · '+(r.participants?.map(x=>x.name).join(', ')||'')+' · '+(r.recordingScope==='partial-participants'?'Partial recording':''):'');seek.max=String(Math.ceil(r.durationMs/1000));list.hidden=more.hidden=true;detail.hidden=false;pos.textContent='0:00 / '+duration(r.durationMs);gap.textContent='';
  const recorded=r.recording&&r.sides?.length>0;audio.hidden=seek.hidden=modes.hidden=pos.hidden=!recorded;loadingText.textContent=recorded?'':'No recording available.';if(recorded)void loadAudio(0);
 }
 back.onclick=()=>{stop();selected=null;detail.hidden=true;list.hidden=false;more.hidden=cursor===null};
 detail.append(back,title,meta,modes,seek,pos,audio,gap,loadingText);
 function render(){list.replaceChildren();for(const r of rows){const b=el('button',null,'calls-row settings-row');const top=el('span',r.caller||'Guest');const line=el('small',date(r.connected)+' · '+duration(r.connectionMs??r.durationMs)+' · '+(r.kind==='video'?'Video':'Audio'));const state=el('small',r.recording&&r.sides?.length?(r.recordingScope==='partial-participants'?'Partial recording':'Recording available'):'Not recorded');const text=el('span');text.append(top,line,state);b.append(text);b.onclick=()=>open(r);list.append(b)}status.textContent=rows.length?'':'No completed calls yet.'}
 async function refresh(older=false){if(loading||closed)return;loading=true;status.textContent='Loading calls';try{const next=await request('intercom.owner.calls.list',{...(older?{before:cursor}:{}),limit:40});if(closed)return;if(!Array.isArray(next))throw Error('Invalid calls');rows=older?[...rows,...next.filter(r=>!rows.some(x=>x.id===r.id))]:next;cursor=next.length===40?next.at(-1).connected:null;more.hidden=cursor===null||!!selected;render()}catch{if(!closed)status.textContent='Calls unavailable. Try again.'}finally{loading=false}}
 more.onclick=()=>void refresh(true);body.append(status,list,more,detail);root.append(body);const ready=refresh();
 return {ready,refresh,show(){visible=true;void refresh();if(selected&&selected.recording&&selected.sides?.length&&!url)void loadAudio(offset)},hide(){visible=false;offset+=Number.isFinite(audio.currentTime)?audio.currentTime*1000:0;stop()},close(){closed=true;stop();body.remove()}};
}


