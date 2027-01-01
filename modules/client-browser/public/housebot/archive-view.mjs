const WEEK=7*86400000,WINDOW=10000,ZOOMS=[WEEK,86400000,21600000,3600000,600000,60000];
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
const fmt=t=>new Date(t).toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'});
export function mountArchive(root,{request,newClient,clock=Date.now,makeAudioContext=()=>new (globalThis.AudioContext||globalThis.webkitAudioContext)()}){
 const shell=el('section',null,'archive-view'),controls=el('div',null,'archive-controls'),camera=el('select'),microphone=el('select'),zoom=el('select'),prev=el('button','‹'),next=el('button','›'),play=el('button','Play'),replay=el('button','Replay'),status=el('p','Loading archive index…','archive-status'),label=el('p','','archive-time');
 const date=el('input');date.type='datetime-local';date.setAttribute('aria-label','Jump to archive time');
 camera.setAttribute('aria-label','Archive camera');microphone.setAttribute('aria-label','Archive microphone');zoom.setAttribute('aria-label','Archive timeline zoom');prev.setAttribute('aria-label','Earlier timeline');next.setAttribute('aria-label','Later timeline');
 for(const [i,name] of ['7 days','1 day','6 hours','1 hour','10 minutes','1 minute'].entries()){const o=el('option',name);o.value=String(i);zoom.append(o)}
 const timeline=el('canvas',null,'archive-timeline');timeline.setAttribute('aria-label','Archive timeline; tap a time to play');const range=el('input');range.type='range';range.step='1000';range.setAttribute('aria-label','Archive time');
 const legend=el('p','Blue: camera sample · green: audio sample · striped: transport index · empty: no indexed record. Zoom to inspect gaps.','archive-legend');
 const visual=el('div',null,'archive-visual'),image=el('img'),gap=el('div','No recorded frame at this time','archive-gap'),audioState=el('p','Audio not playing','archive-audio'),audioProvenance=el('p','','archive-basis');replay.disabled=true;replay.setAttribute('aria-label','Replay same archive start time');image.alt='Selected archived camera frame';image.hidden=true;visual.append(image,gap);status.setAttribute('role','status');
 const detail=el('section',null,'archive-detail'),filmstrip=el('div',null,'archive-filmstrip'),wave=el('canvas',null,'archive-wave'),detailLabel=el('p','','archive-basis'); detail.hidden=true; filmstrip.setAttribute('role','group'); filmstrip.setAttribute('aria-label','Recorded camera frames'); wave.setAttribute('aria-label','Recorded microphone waveform'); detail.append(detailLabel,filmstrip,wave); let detailWindow=null;
 const modes=[['raw','Raw','pc-mic'],['echo','Echo-cancelled','pc-mic-echo-cancelled'],['gain','Voice gain','pc-mic-postgain']],modeGroup=el('div',null,'archive-audio-modes');modeGroup.setAttribute('role','group');modeGroup.setAttribute('aria-label','Microphone processing');const modeButtons={};let mode='raw';for(const [id,text] of modes){const b=el('button',text);b.type='button';b.setAttribute('aria-pressed',String(id==='raw'));modeButtons[id]=b;modeGroup.append(b)} 
 const selectors=el('div',null,'archive-selectors');for(const [text,n] of [['Camera',camera],['Microphone',microphone],['Zoom',zoom]]){const l=el('label',text);l.append(n);selectors.append(l)}controls.append(selectors,prev,next,date,play,replay);
 shell.append(controls,modeGroup,audioProvenance,label,timeline,range,detail,legend,status,visual,audioState,el('p','Playback aligns recorded receiver UTC timestamps. Physical camera exposure and acoustic clocks may differ.','archive-basis'));root.append(shell);
 let lastStart=null;let ownerOffset=0;const ownerClock=()=>clock()+ownerOffset;
 let closed=false,visible=true,loaded=false,index=null,sourceList=[],now=clock(),duration=WEEK,end=now,start=end-duration,selected=now-60000,serial=0,playing=false,loading=false,playhead=selected,anchorAt=0,anchorTime=0,current=null,ahead=null,pendingAhead=null,frameId=null,audioCtx=null,audioNodes=[],cursorIndex=0,shownUrl=null;
 const indexClient=newClient();let mediaClient=newClient();
 let archiveQueue=Promise.resolve();function queuedArchive(fn){const task=archiveQueue.then(fn);archiveQueue=task.catch(()=>{});return task}const ix=(op,input)=>queuedArchive(()=>indexClient.request(op,input)),rpc=(op,input)=>mediaClient.request(op,input);
 const timeNow=()=>audioCtx&&audioCtx.state==='running'?audioCtx.currentTime*1000:performance.now();
 function timeLabel(t){label.textContent=fmt(t);range.value=String(Math.round(t));date.value=new Date(t-new Date(t).getTimezoneOffset()*60000).toISOString().slice(0,16)}
 function viewAround(t,span=duration){duration=span;now=ownerClock();const lo=now-WEEK+1000;end=Math.min(now,Math.max(lo+span,t+span/2));start=Math.max(lo,end-span);if(end<=start){start=lo;end=now}range.min=String(Math.round(start));range.max=String(Math.round(end));timeLabel(selected)}
 function draw(){
  const w=Math.max(1,timeline.clientWidth),h=76,dpr=Math.max(1,devicePixelRatio||1);if(timeline.width!==Math.round(w*dpr)||timeline.height!==Math.round(h*dpr)){timeline.width=Math.round(w*dpr);timeline.height=Math.round(h*dpr)}
  const c=timeline.getContext('2d');c.setTransform(dpr,0,0,dpr,0,0);c.clearRect(0,0,w,h);c.fillStyle='#101217';c.fillRect(0,0,w,h);
  const lanes=index?.lanes||[],bins=index?.bins||160,rowH=lanes.length?Math.min(26,52/lanes.length):25,bw=w/bins;
  lanes.forEach((lane,n)=>{for(let i=0;i<bins;i++){const v=lane.bins[i],x=i*bw,y=4+n*rowH;if(v&1){c.fillStyle=lane.kind==='microphone'?'#46cda0':'#4596f2';c.fillRect(x,y,Math.max(1,bw-.5),rowH-3)}else if(v&2){c.fillStyle='#59687b';c.fillRect(x,y,Math.max(1,bw-.5),rowH-3)}}});
  c.strokeStyle='#31343b';c.beginPath();c.moveTo(0,60);c.lineTo(w,60);c.stroke();c.fillStyle='#a2a8b3';c.font='10px monospace';c.textAlign='left';c.fillText(fmt(start).split(',')[0],2,72);c.textAlign='right';c.fillText(fmt(end).split(',')[0],w-2,72);
  const t=playing?playhead:selected,x=(t-start)/(end-start)*w;if(x>=0&&x<=w){c.strokeStyle='#fff';c.beginPath();c.moveTo(x,0);c.lineTo(x,61);c.stroke()}
 }
 const ro=typeof ResizeObserver==='function'?new ResizeObserver(draw):null;ro?.observe(timeline);
 async function refreshIndex(){const g=++cursorIndex;if(!visible||closed)return;const ids=[camera.value,activeMic()].filter(Boolean);if(!ids.length){index=null;draw();return}status.textContent='Reading archive index…';try{const x=await ix('archive.timeline',{startMs:start,endMs:end,sources:ids,bins:160});if(g!==cursorIndex||closed)return;index=x;draw();if(!playing&&!loading)status.textContent=x.archiveEnabled?'Select a time on the timeline.':'Archive is not enabled.'}catch{if(g===cursorIndex&&!closed&&!playing&&!loading)status.textContent='Archive index unavailable; try another time.'}}
 function activeMic(){if(microphone.value==='pc-mic'){return modes.find(x=>x[0]===mode)?.[2]||'pc-mic'}return microphone.value}
 function provenance(){const pc=microphone.value==='pc-mic';modeGroup.hidden=!microphone.value;for(const [id,,source] of modes){const b=modeButtons[id];b.disabled=id!=='raw'&&(!pc||!sourceList.some(x=>x.id===source));b.setAttribute('aria-pressed',String(id===mode))}audioProvenance.textContent=activeMic()==='pc-mic-postgain'?'PC microphone · gain-adjusted. Shared room mic after configured processing and speech gain, before send; not necessarily forwarded call audio.':activeMic()==='pc-mic-echo-cancelled'?'PC microphone · echo-cancelled. Recorded processed microphone.':sourceList.find(x=>x.id===activeMic())?.description||'';audioProvenance.hidden=!audioProvenance.textContent}
 function switchAudio(next){if(closed||!visible)return;const t=playing?playhead:selected,wasPlaying=playing||loading;stop({keep:false});selected=t;mode=next;index=null;timeLabel(t);provenance();draw();if(wasPlaying)void startAt(t,{remember:false});else void refreshIndex()}
 for(const [id] of modes)modeButtons[id].onclick=()=>{if(id!==mode&&!modeButtons[id].disabled)switchAudio(id)}

 function options(select,kind){select.replaceChildren();const none=el('option','None');none.value='';select.append(none);for(const x of sourceList.filter(s=>s.kind===kind&&!(kind==='microphone'&&['pc-mic-echo-cancelled','pc-mic-postgain'].includes(s.id)))){const o=el('option',x.label);o.value=x.id;select.append(o)}}
 async function init(){try{const x=await ix('archive.sources');if(closed)return;sourceList=x.sources||[];options(camera,'camera');options(microphone,'microphone');if(camera.options.length>1)camera.selectedIndex=1;if(sourceList.some(s=>s.id==='pc-mic'))microphone.value='pc-mic';else if(microphone.options.length>1)microphone.selectedIndex=1;provenance();ownerOffset=Number.isFinite(x.nowMs)?x.nowMs-clock():0;now=ownerClock();selected=now-60000;viewAround(selected,WEEK);loaded=true;await refreshIndex()}catch{status.textContent='Archive unavailable.'}}
 function cancelAudio(){for(const x of audioNodes)try{x.stop()}catch{}audioNodes=[]}
 function release(w){if(!w)return;for(const item of w.items||[])if(item.url)URL.revokeObjectURL(item.url)}
 function clearWindows(){detailWindow=null;detail.hidden=true;filmstrip.replaceChildren();wave.hidden=true;release(current);release(ahead);current=ahead=null;pendingAhead=null;shownUrl=null;image.removeAttribute('src');image.hidden=true;gap.hidden=false}
 function stop({keep=true}={}){mediaClient.close();mediaClient=newClient();if(playing)selected=playhead;playing=false;loading=false;++serial;cancelAudio();cancelAnimationFrame(frameId);frameId=null;clearWindows();play.textContent='Play';if(keep)timeLabel(selected);draw();audioState.textContent='Audio not playing'}
 async function fetchWindow(at,g){
  const e=Math.min(ownerClock(),at+WINDOW);if(e-at<1000)return null;
  const media=mediaClient;const ask=(op,input)=>media.request(op,input);const args={startMs:at,endMs:e,videoSource:camera.value||null,audioSource:activeMic()||null};const m=await queuedArchive(()=>{if(g!==serial||closed)return null;return ask('archive.window.open',args)});if(!m)return null;
  if(!m||!Number.isSafeInteger(m.byteLength)||m.byteLength<0||!Number.isSafeInteger(m.chunkSize)||m.chunkSize<1||!Array.isArray(m.items))throw Error('Archive package unavailable');
  try{
   if(closed||g!==serial)return null;const bytes=new Uint8Array(m.byteLength);
   for(let offset=0;offset<m.byteLength;offset+=m.chunkSize){const r=await ask('archive.window.chunk',{id:m.id,offset});if(r.id!==m.id||r.offset!==offset||r.byteLength!==m.byteLength||!(r.bytes instanceof Uint8Array)||r.bytes.length!==Math.min(m.chunkSize,m.byteLength-offset))throw Error('Archive chunk mismatch');bytes.set(r.bytes,offset)}
   if(closed||g!==serial)return null;
   const items=[];
   for(const x of m.items){if(!Number.isSafeInteger(x.offset)||!Number.isSafeInteger(x.length)||x.offset<0||x.length<1||x.offset+x.length>bytes.length)continue;const raw=bytes.slice(x.offset,x.offset+x.length);
    if(x.kind==='video-frame'&&x.mime==='image/jpeg')items.push({...x,url:URL.createObjectURL(new Blob([raw],{type:x.mime}))});
    if(x.kind==='audio-run'&&x.mime==='audio/wav'&&audioCtx){try{const buffer=await audioCtx.decodeAudioData(raw.buffer);items.push({...x,buffer})}catch{}}
   }
   return {...m,items,scheduled:false};
  }finally{try{if(g===serial&&!closed)await ask('archive.window.close',{id:m.id})}catch{}}
 }
 function scheduleAudio(w){if(!w||w.scheduled||!audioCtx||audioCtx.state!=='running'||!playing)return;w.scheduled=true;const t=anchorAt+(timeNow()-anchorTime);
  for(const item of w.items){if(!item.buffer||item.endMs<=t)continue;const node=audioCtx.createBufferSource();node.buffer=item.buffer;node.connect(audioCtx.destination);const skip=Math.max(0,(t-item.startMs)/1000),delay=Math.max(0,(item.startMs-t)/1000),left=Math.min(node.buffer.duration-skip,(item.endMs-Math.max(t,item.startMs))/1000);if(left<=0)continue;node.start(audioCtx.currentTime+delay,skip,left);audioNodes.push(node);node.onended=()=>{audioNodes=audioNodes.filter(x=>x!==node)}}
 }
 function showDetail(w){
  detailWindow=w;filmstrip.replaceChildren();detail.hidden=!w;if(!w)return;
  detailLabel.textContent=fmt(w.startMs)+' – '+new Date(w.endMs).toLocaleTimeString();
  const frames=w.items.filter(x=>x.kind==='video-frame'&&x.url&&x.atMs>=w.startMs).sort((a,b)=>a.atMs-b.atMs);
  const picks=frames.length<=12?frames:Array.from({length:12},(_,i)=>frames[Math.round(i*(frames.length-1)/11)]);
  filmstrip.hidden=!camera.value;
  if(camera.value&&!picks.length)filmstrip.append(el('p','No recorded frames in this interval','archive-basis'));
  for(const f of picks){const button=el('button',null,'archive-filmstrip-frame'),thumb=el('img'),label=el('span',new Date(f.atMs).toLocaleTimeString());button.type='button';thumb.alt='';thumb.src=f.url;button.setAttribute('aria-label','Seek to '+fmt(f.atMs));button.onclick=()=>void startAt(f.atMs);button.append(thumb,label);filmstrip.append(button)}
  wave.hidden=!activeMic();if(wave.hidden)return;
  const ctx=wave.getContext('2d'),width=320,height=48,bins=160,duration=w.endMs-w.startMs;wave.width=width;wave.height=height;ctx.fillStyle='#101217';ctx.fillRect(0,0,width,height);
  if(duration<=0)return;const low=new Float32Array(bins),high=new Float32Array(bins),coverage=new Uint8Array(bins);
  for(const item of w.items){if(item.kind!=='audio-run'||!item.buffer)continue;const a=item.buffer.getChannelData(0);for(let i=0;i<bins;i++){const lo=Math.max(w.startMs+i*duration/bins,item.startMs),hi=Math.min(w.startMs+(i+1)*duration/bins,item.endMs);if(hi<=lo)continue;const x=Math.max(0,Math.floor((lo-item.startMs)*item.buffer.sampleRate/1000)),y=Math.min(a.length,Math.ceil((hi-item.startMs)*item.buffer.sampleRate/1000));if(y<=x)continue;coverage[i]=1;for(let j=x;j<y;j+=Math.max(1,Math.floor((y-x)/240))){low[i]=Math.min(low[i],a[j]);high[i]=Math.max(high[i],a[j])}}}
  ctx.fillStyle='#46cda0';for(let i=0;i<bins;i++){if(!coverage[i])continue;const y=height/2-high[i]*(height/2-2),h=Math.max(1,(high[i]-low[i])*(height/2-2));ctx.fillRect(i*width/bins,y,Math.max(1,width/bins-.35),h)}
  wave.onclick=e=>{if(detailWindow!==w)return;const r=wave.getBoundingClientRect();void startAt(w.startMs+Math.max(0,Math.min(.999,(e.clientX-r.left)/r.width))*duration)};
 }
 function pause(){if(!playing||!current){stop();return}mediaClient.close();mediaClient=newClient();++serial;playing=false;loading=false;selected=playhead;cancelAudio();cancelAnimationFrame(frameId);frameId=null;release(ahead);ahead=null;pendingAhead=null;play.textContent='Play';status.textContent='Paused';timeLabel(selected);draw();renderAt(selected,current)}
 function renderAt(t,w){if(w!==detailWindow)showDetail(w);const v=(w?.items||[]).filter(x=>x.kind==='video-frame'&&x.atMs<=t).sort((a,b)=>b.atMs-a.atMs)[0];if(v&&t-v.atMs<=1500){if(shownUrl!==v.url){image.src=v.url;shownUrl=v.url}image.hidden=false;gap.hidden=true}else{image.hidden=true;gap.hidden=false;shownUrl=null;image.removeAttribute('src');gap.textContent=camera.value?'No recorded frame at this time':'No camera selected'}
  const audio=(w?.items||[]).some(x=>x.kind==='audio-run'&&x.startMs<=t&&x.endMs>t&&x.buffer);audioState.textContent=activeMic()?(audio?'Recorded microphone audio':'No recorded audio at this time'):'No microphone selected';
 }
 function prefetch(g){if(pendingAhead||ahead||!current||current.endMs>=ownerClock()-1000)return;pendingAhead=fetchWindow(current.endMs,g).then(w=>{if(g!==serial||closed){release(w);return null}ahead=w;if(ahead&&playing)scheduleAudio(ahead);return w}).catch(()=>null).finally(()=>{if(g===serial)pendingAhead=null})}
 function resumeClock(t){playhead=t;anchorAt=t;anchorTime=timeNow();playing=true;loading=false;play.textContent='Pause';status.textContent='Playing archived observations';scheduleAudio(current);scheduleAudio(ahead);void prefetch(serial);frameId=requestAnimationFrame(tick)}
 async function advance(g){if(loading||g!==serial)return;loading=true;playing=false;cancelAudio();playhead=current?.endMs??playhead;selected=playhead;status.textContent='Loading next archive interval…';timeLabel(playhead);draw();
  let w=ahead;if(!w&&pendingAhead)w=await pendingAhead;if(!w&&g===serial)try{w=await fetchWindow(playhead,g)}catch{}
  if(g!==serial||closed){release(w);return}if(!w){stop();status.textContent='Reached available archive end or next interval unavailable.';return}
  release(current);current=w;ahead=null;current.scheduled=false;resumeClock(playhead);
 }
 function tick(){if(!playing||closed||!visible)return;const g=serial,t=anchorAt+(timeNow()-anchorTime);playhead=Math.min(t,current?.endMs??t);
  if(current&&t>=current.endMs){if(ahead){const old=current;current=ahead;ahead=null;release(old);scheduleAudio(current);prefetch(g)}else{void advance(g);return}}
  renderAt(playhead,current);timeLabel(playhead);draw();frameId=requestAnimationFrame(tick)
 }
 async function startAt(t,{remember=true}={}){if(closed||!visible||!camera.value&&!activeMic())return;stop({keep:false});const g=serial;selected=Math.max(ownerClock()-WEEK+1000,Math.min(ownerClock()-1000,t));playhead=selected;if(remember||lastStart===null)lastStart=selected;replay.disabled=false;timeLabel(selected);draw();
  if(activeMic()){try{audioCtx??=makeAudioContext();await audioCtx.resume()}catch{}}
  loading=true;status.textContent='Loading selected recorded interval.';for(let attempt=0;attempt<(remember?1:3);attempt++){try{const w=await fetchWindow(selected,g);if(g!==serial||closed){release(w);return}if(!w){loading=false;status.textContent='No archive interval available.';return}current=w;resumeClock(selected);return}catch{if(g!==serial||closed)return;if(attempt+1<(remember?1:3)){await new Promise(r=>setTimeout(r,350));if(g!==serial||closed)return}else{loading=false;status.textContent='Selected archive interval unavailable.'}}}
 }
 function changeRange(span,center=selected){viewAround(center,span);void refreshIndex()}
 camera.onchange=()=>{stop();void refreshIndex()};microphone.onchange=()=>switchAudio('raw');zoom.onchange=()=>changeRange(ZOOMS[Number(zoom.value)]);prev.onclick=()=>changeRange(duration,start-duration/2);next.onclick=()=>changeRange(duration,end+duration/2);
 play.onclick=()=>{if(playing)pause();else if(loading)stop();else void startAt(selected)};replay.onclick=()=>{if(lastStart!==null)void startAt(lastStart)};
 timeline.onclick=e=>{const r=timeline.getBoundingClientRect();void startAt(start+Math.max(0,Math.min(1,(e.clientX-r.left)/r.width))*(end-start))};
 timeline.addEventListener('wheel',e=>{e.preventDefault();const i=Math.max(0,Math.min(ZOOMS.length-1,Number(zoom.value)+(e.deltaY<0?1:-1)));zoom.value=String(i);changeRange(ZOOMS[i])},{passive:false});
 range.oninput=()=>{selected=Number(range.value);timeLabel(selected);draw()};range.onchange=()=>void startAt(Number(range.value));date.onchange=()=>{const t=new Date(date.value).getTime();if(Number.isFinite(t)){selected=t;viewAround(t,duration);void refreshIndex();void startAt(t)}};
 const ready=init();
 return {ready,refresh:refreshIndex,show(){visible=true;if(loaded)void refreshIndex()},hide(){visible=false;stop()},close(){closed=true;visible=false;stop();ro?.disconnect();indexClient.close();mediaClient.close();void audioCtx?.close();shell.remove()}};
}
