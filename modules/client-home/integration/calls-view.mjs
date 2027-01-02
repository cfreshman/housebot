const stamp=new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})
const stampWithYear=new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit'})
function callDate(ms){
 if(!Number.isFinite(ms))return ''
 return (new Date(ms).getFullYear()===new Date().getFullYear()?stamp:stampWithYear).format(ms)
}
function callerLabel(row){
 const name=typeof row.caller==='string'?row.caller.trim():''
 if(name&&!/^(?:(?:fixture|test|synthetic|guest|caller|participant|browser|device|call|peer)[-_:. /][\w:.-]{4,}|[a-f\d-]{22,}|[a-z\d_-]{32,})$/i.test(name))return name
 return row.group?'Group call':'Guest'
}
function callGlyph(kind){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
 const path=document.createElementNS(svg.namespaceURI,'path')
 const shapes={
  video:'M3 6h12v12H3z M15 10l6-3v10l-6-3z',
  audio:'M7 3H4a1 1 0 0 0-1 1c0 9 8 17 17 17a1 1 0 0 0 1-1v-3.4l-5-2.2-2 2a14 14 0 0 1-6.4-6.4l2-2L7 3z',
  recording:'M8 5l10 7-10 7z',pause:'M7 5h4v14H7z M13 5h4v14h-4z',details:'M9 6l6 6-6 6'
 }
 svg.setAttribute('viewBox','0 0 24 24')
 svg.setAttribute('aria-hidden','true')
 svg.setAttribute('class','call-symbol '+kind)
 path.setAttribute('d',shapes[kind])
 svg.append(path)
 return svg
}
function callRow(row,duration,open){
 const button=document.createElement('button'),text=document.createElement('span')
 const name=document.createElement('strong'),line=document.createElement('small')
 button.type='button'
 button.className='calls-row hb-card'
 name.textContent=callerLabel(row)
 line.textContent=[callDate(row.connected),duration(row.connectionMs??row.durationMs),
  row.recording&&row.recordingScope==='partial-participants'?'Partial recording':''].filter(Boolean).join(' · ')
 const video=row.kind==='video',recorded=!!(row.recording&&row.sides?.length)
 button.setAttribute('aria-label',[name.textContent,video?'Video call':'Audio call',line.textContent,recorded?'Recording available':''].filter(Boolean).join(', '))
 text.append(name,line)
 button.append(callGlyph(video?'video':'audio'),text,callGlyph(recorded?'recording':'details'))
 button.onclick=()=>open(row)
 return button
}
export {callRow,callerLabel,callDate}

const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
const duration=ms=>{let s=Math.floor(Math.max(0,ms||0)/1000);const h=Math.floor(s/3600),m=Math.floor(s%3600/60);return (h?h+':':'')+(h?String(m).padStart(2,'0'):m)+':'+String(s%60).padStart(2,'0')};
const date=ms=>Number.isFinite(ms)?new Date(ms).toLocaleString():'Unknown time';
export function mountCalls(root,{request,newClient}){
 let closed=false,visible=true,generation=0,selected=null,offset=0,url=null,mediaClient=null,rows=[],cursor=null,loading=false;
 const list=el('div',null,'calls-list'),status=el('p','Loading calls','muted'),body=el('section',null,'calls-library'),detail=el('section',null,'calls-detail');detail.hidden=true;
 const more=el('button','Older calls','calls-more');more.hidden=true;
 const audio=el('audio');audio.controls=false;audio.hidden=true;audio.preload='none';
 const seek=el('input');seek.type='range';seek.className='calls-seek';seek.min='0';seek.max='0';seek.step='1';seek.setAttribute('aria-label','Call playback position');
 const player=el('div',null,'calls-playback'),playButton=el('button',null,'calls-play'),scrub=el('div',null,'calls-scrub'),pos=el('div',null,'calls-times'),elapsed=el('span','0:00'),total=el('span','0:00'),gap=el('p','','muted'),loadingText=el('p','','muted'),modes=el('div',null,'controls calls-modes');playButton.type='button';pos.append(elapsed,total);scrub.append(seek,pos);player.append(playButton,scrub);loadingText.setAttribute('role','status');
 const title=el('h2'),meta=el('p','','muted'),back=el('button','Back to calls','calls-back');back.type='button';
 let side='mix',pageLength=0,rangeEnd=0,positionMs=0,loadingAudio=false,scrubbing=false;
 const revoke=()=>{audio.pause();audio.removeAttribute('src');audio.load();if(url)URL.revokeObjectURL(url);url=null};
 const reflectPlay=()=>{const playing=!audio.paused;playButton.setAttribute('aria-label',playing?'Pause recording':'Play recording');playButton.replaceChildren(callGlyph(playing?'pause':'recording'));playButton.disabled=loadingAudio||!selected?.recording};
 const stop=()=>{generation++;loadingAudio=false;scrubbing=false;revoke();mediaClient?.close?.();mediaClient=null;loadingText.textContent='';reflectPlay();};
 const renderPosition=t=>{const end=Math.max(0,selected?.durationMs??0);positionMs=Math.max(0,Math.min(end,Number.isFinite(t)?t:0));seek.value=String(Math.round(positionMs));seek.style.setProperty('--progress',(end?positionMs/end*100:0)+'%');elapsed.textContent=duration(positionMs);total.textContent=duration(end);seek.setAttribute('aria-valuetext',elapsed.textContent+' of '+total.textContent)};
 const updatePosition=()=>{if(url&&!loadingAudio&&!scrubbing)renderPosition(offset+(Number.isFinite(audio.currentTime)?audio.currentTime*1000:0))};
 const tryPlay=async()=>{try{await audio.play();loadingText.textContent=''}catch{loadingText.textContent='Tap play to continue.'}finally{reflectPlay()}};
 playButton.onclick=()=>{if(!selected?.recording||loadingAudio)return;if(!audio.paused){audio.pause();return}if(!url||positionMs>=selected.durationMs)void loadAudio(positionMs>=selected.durationMs?0:positionMs,{play:true});else void tryPlay()};reflectPlay();
 async function loadAudio(at,{play=false}={}){
  if(closed||!visible||!selected?.recording)return;
  // The final position is the exclusive end of the recording. Reopen at
  // zero on a track switch or view restore there. Preserve any in-range seek.
  if(at>=selected.durationMs)at=0;
  const g=++generation;loadingAudio=true;renderPosition(at);revoke();reflectPlay();loadingText.textContent='Loading audio';gap.textContent='';
  try{
   mediaClient??=newClient?.()??{request};const row=selected,chosen=side;
   const result=await mediaClient.request('intercom.owner.calls.audio',{id:row.id,side:chosen,offsetMs:Math.floor(at),durationMs:30000});
   if(closed||!visible||g!==generation||row!==selected)return;
   if(result.kind!=='call-audio-wav'||!(result.bytes instanceof Uint8Array)||!Number.isFinite(result.durationMs)||result.durationMs<=0)throw Error('Invalid recording');
   offset=result.offsetMs;pageLength=result.durationMs;rangeEnd=offset+pageLength;
   const cov=result.coverage||{};const relevant=chosen==='mix'?Object.keys(cov):[chosen];
   const gaps=relevant.filter(s=>cov[s]?.gapsMs?.length).map(s=>s==='room'?'Room':row.sides?.find(x=>x.side===s)?.label||'Guest');
   gap.textContent=gaps.length?gaps.join(' and ')+' audio has gaps in this part. Missing audio is silent.':'';
   url=URL.createObjectURL(new Blob([result.bytes],{type:'audio/wav'}));audio.src=url;loadingAudio=false;loadingText.textContent='';renderPosition(offset);reflectPlay();
   if(play)void tryPlay();
  }catch{if(g===generation){loadingAudio=false;mediaClient?.close?.();mediaClient=null;loadingText.textContent='Recording unavailable. Try again.';reflectPlay()}}
 }
 let buttons={};
 function renderModes(r){
  modes.replaceChildren();buttons={};
  const items=r.group?[['mix',r.recordingScope==='partial-participants'?'Recorded tracks':'Everyone recorded'],...(r.sides||[]).map(x=>[x.side,x.label||x.side])]:[['mix','Both sides'],['room','Room'],['guest','Guest']];
  for(const [key,label]of items){const b=el('button',label);b.type='button';b.setAttribute('aria-pressed',String(key===side));b.disabled=key!=='mix'&&!r.sides?.some(x=>x.side===key&&x.samples>0);b.onclick=()=>{if(key===side)return;const at=positionMs,play=!audio.paused;side=key;for(const [k,n]of Object.entries(buttons))n.setAttribute('aria-pressed',String(k===side));void loadAudio(at,{play})};buttons[key]=b;modes.append(b)}
 }
 audio.addEventListener('timeupdate',updatePosition);audio.addEventListener('play',reflectPlay);audio.addEventListener('pause',reflectPlay);audio.addEventListener('ended',()=>{if(selected&&rangeEnd<selected.durationMs)void loadAudio(rangeEnd,{play:true});else if(selected){renderPosition(selected.durationMs);reflectPlay()}});
 seek.addEventListener('input',()=>{scrubbing=true;renderPosition(Number(seek.value))});
 const commitSeek=()=>{if(!selected?.recording)return;const at=Number(seek.value),play=!audio.paused;scrubbing=false;if(at>=selected.durationMs){stop();offset=selected.durationMs;renderPosition(offset);return}void loadAudio(at,{play})};
 seek.addEventListener('change',commitSeek);
 seek.addEventListener('keydown',e=>{const delta={ArrowLeft:-1000,ArrowDown:-1000,ArrowRight:1000,ArrowUp:1000}[e.key];if(delta===undefined&&!['Home','End'].includes(e.key))return;e.preventDefault();renderPosition(e.key==='Home'?0:e.key==='End'?selected?.durationMs??0:positionMs+delta);commitSeek()});
 function open(r){stop();selected=r;offset=0;side='mix';renderModes(r);title.textContent=callerLabel(r);meta.textContent=callDate(r.connected)+' · '+(r.kind==='video'?'Video call':'Audio call')+' · '+duration(r.connectionMs??r.durationMs)+' connected'+(r.group?' · '+(r.participants?.map(x=>x.name).join(', ')||'')+' · '+(r.recordingScope==='partial-participants'?'Partial recording':''):'');seek.max=String(Math.max(0,r.durationMs));list.hidden=more.hidden=true;detail.hidden=false;renderPosition(0);gap.textContent='';
  const recorded=r.recording&&r.sides?.length>0;player.hidden=modes.hidden=!recorded;reflectPlay();loadingText.textContent=recorded?'':'No recording available.';if(recorded)void loadAudio(0);
 }
 back.onclick=()=>{stop();selected=null;detail.hidden=true;list.hidden=false;more.hidden=cursor===null};
 detail.append(back,title,meta,modes,player,audio,gap,loadingText);
 function render(){
  list.replaceChildren(...rows.map(row=>callRow(row,duration,open)))
  status.textContent=rows.length?'':'No calls yet.'
 }
 async function refresh(older=false){if(loading||closed)return;loading=true;status.textContent='Loading calls';try{const next=await request('intercom.owner.calls.list',{...(older?{before:cursor}:{}),limit:40});if(closed)return;if(!Array.isArray(next))throw Error('Invalid calls');rows=older?[...rows,...next.filter(r=>!rows.some(x=>x.id===r.id))]:next;cursor=next.length===40?next.at(-1).connected:null;more.hidden=cursor===null||!!selected;render()}catch{if(!closed)status.textContent='Calls unavailable. Try again.'}finally{loading=false}}
 more.onclick=()=>void refresh(true);body.append(status,list,more,detail);root.append(body);const ready=refresh();
 return {ready,refresh,show(){visible=true;if(selected&&selected.recording&&selected.sides?.length&&!url)void loadAudio(positionMs)},hide(){visible=false;updatePosition();stop()},close(){closed=true;stop();body.remove()}};
}


