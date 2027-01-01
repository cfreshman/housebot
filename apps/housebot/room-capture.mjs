import {roomLink} from './room-capture-transfer.mjs'
import {signals} from './capture-signals.mjs'
const fmt=b=>b<1000?b+' B':b<100000?(b/1000).toFixed(1)+' kB':(b/1e6).toFixed(2)+' MB',mono=()=>performance.now(),stamp=()=>({mono:mono(),utc:Date.now()})
const three=o=>o?[o.x,o.y,o.z]:null
const motionAccess=k=>{
 const api=window[k]
 if(!api)return Promise.resolve('unavailable')
 if(typeof api.requestPermission!=='function')return Promise.resolve('no-prompt')
 try{return Promise.resolve(api.requestPermission()).catch(()=>'denied')}catch{return Promise.resolve('denied')}
}
function settings(track){
 const s=track?.getSettings?.()||{}
 return Object.fromEntries(Object.entries(s).filter(([k])=>!['deviceId','groupId'].includes(k)))
}
import {requestVideo as videoOptions,negotiate,qualityLabel,chooseRecorder} from './capture-quality.mjs'
export async function openRoomCapture({newClient,identity,onSaved=()=>{}}){
 const host=document.createElement('div'),ui=host.attachShadow({mode:'open'}),$=id=>ui.getElementById(id)
 ui.innerHTML=`<style>
 *{box-sizing:border-box} [hidden]{display:none!important}
 dialog{width:min(520px,100vw);max-width:100vw;max-height:100dvh;margin:auto;border:1px solid var(--border);border-radius:14px;color:var(--text);background:var(--surface);padding:0;overflow:auto;overscroll-behavior:contain;font:14px/1.45 var(--mono);color-scheme:dark}
 dialog::backdrop{background:var(--overlay)}
 @media(max-width:600px){dialog{width:100vw;max-width:100vw;height:100dvh;max-height:100dvh;margin:0;border:0;border-radius:0;}}
 header,.row,label{display:flex;align-items:center;justify-content:space-between}
 header{padding:max(12px,env(safe-area-inset-top)) 18px 12px;border-bottom:1px solid var(--border)}
 h1,h2,p{margin:0}h1{font-size:18px;font-weight:700}h2{font-size:20px;line-height:1.3;margin-bottom:7px;font-weight:700}
 button,input{font:inherit;cursor:pointer;touch-action:manipulation}button{border:1px solid var(--border);color:inherit;border-radius:7px;min-height:44px;font-weight:600;background:var(--secondary)}button:active{background:var(--secondary)}button:disabled{opacity:.5}
 #close{width:44px;background:transparent;border:0;font-size:22px;font-weight:400;color:var(--muted)}
 #preview{position:relative;display:none;place-items:center;background:var(--background);overflow:hidden}
 #preview.live{display:grid;height:clamp(226px,49dvh,460px);background:var(--background);border-bottom:1px solid var(--border)}
 video,#scene{position:absolute;width:100%;height:100%;object-fit:contain;inset:0}#scene{display:none!important}#mark{display:none!important}
 #clock{position:absolute;top:12px;left:13px;border-radius:6px;padding:6px 10px;background:var(--overlay);border:1px solid var(--secondary);font:600 13px var(--mono);z-index:2}
 #clock:before{content:'';display:inline-block;background:var(--accent);width:8px;height:8px;margin-right:7px;border-radius:50%}
 main{padding:20px 18px max(22px,env(safe-area-inset-bottom))}p{font-size:13px;color:var(--muted)}
 #options{margin:20px 0 18px;border-top:1px solid var(--border)}label{border-bottom:1px solid var(--border);min-height:52px;gap:12px;padding:9px 0}input{accent-color:var(--accent);width:22px;height:22px;flex:none}small{font-size:12px;color:var(--muted)}label span{display:grid;gap:4px}
 #action{width:100%;background:var(--accent);color:var(--surface);margin-top:18px;font-size:15px;min-height:52px;border:0}#action.stop{color:var(--background);background:var(--alert)}#action:active{background:var(--secondary)}
 #resume{border:1px solid var(--border);background:var(--raised)}
 footer{display:none}#progress{padding:16px 0 0}progress{accent-color:var(--accent);width:100%;height:8px;margin:7px 0}
 .row{gap:6px;font-size:12px;font-variant-numeric:tabular-nums;color:var(--secondary)}#warn{font-size:12px;color:var(--secondary);border-left:2px solid var(--accent);padding-left:9px;margin-top:10px}
 #sensors{display:none!important}#quality{font-size:12px;color:var(--muted);margin-top:4px}
 #transferNote{margin-top:4px;font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
 #speakerStatus{font-size:12px;color:var(--muted);margin-top:7px}
 </style><dialog aria-labelledby="title"><header><h1 id="title">Room capture</h1><button id="close" aria-label="Close">×</button></header>
 <section id="preview"><svg id="scene" viewBox="0 0 370 230" fill="none" stroke="var(--camera)" stroke-width="1.4">
 <path d="M61 154 188 85 310 154 185 220Z" fill="var(--structure)" opacity=".6"/><path d="M61 154V80L188 14 310 80V154L188 85Z" fill="var(--structure)" opacity=".54"/>
 <path d="M61 154V80L188 14 310 80V154L185 220Z M61 154 188 85 310 154M188 85V14M81 142V90L123 68V119M230 76V50L284 80V108Z" opacity=".64"/>
 <path d="M120 150 193 111 244 138 171 178ZM120 150V169M244 138V155M171 178V196" stroke="var(--text)"/>
 <path d="M108 168Q58 139 169 101T255 177" stroke-dasharray="3 7" stroke-width="3" stroke-linecap="round"/>
 <rect x="239" y="153" width="25" height="44" rx="5" fill="var(--camera)" stroke="var(--text)" transform="rotate(17 251 175)"/><circle cx="250" cy="161" r="3" fill="var(--background)"/></svg>
 <video id="video" muted playsinline autoplay hidden></video><canvas id="mark" width="384" height="384" hidden></canvas><span id="clock" hidden>00:00</span></section>
 <main><h2 id="head">Scan the room</h2><p id="desc">Walk slowly and capture the room from different angles.</p>
 <div id="options"><label>Motion and orientation<input id="motion" type="checkbox" checked></label>
 <label>Record microphone<input type="checkbox" id="mic"></label>
 
 <label><span>Play phone chirps<small>Turn up phone media volume first.</small></span><input type="checkbox" id="sound"></label>
 <label id="speakerChoice" hidden><span>Test room speakers<small id="speakerNames"></small><small>Plays a short calibration sound from each room speaker.</small></span><input type="checkbox" id="speakers"></label></div>
 <p id="speakerStatus" hidden></p>
 <p id="quality" hidden></p><div id="progress" hidden><div class="row"><span id="amount"></span><span id="saved"></span></div><progress id="bar" max="1" value="0"></progress><p id="transferNote"></p><div id="sensors"></div></div>
 <p id="warn" hidden></p><button id="action" disabled>Checking connection…</button>
 <button id="resume" style="margin-top:8px;width:100%;min-height:42px;font-size:13px" hidden>Resume earlier upload</button><footer><span>Owner only</span><span id="where">Private transfer to your home server</span></footer></main></dialog>`
 document.body.append(host)
 const dialog=ui.querySelector('dialog'),action=$('action'),video=$('video')
 let speakers=[],cueBusy=false,trialStarted=false
 async function timedChecks(session){
   if(cueBusy||trialStarted||!recording||!$('speakers').checked||!speakers.length)return
   trialStarted=true;cueBusy=true
   const alive=()=>session===id&&recording&&!document.hidden&&!closing
   const sleep=ms=>new Promise(r=>setTimeout(r,ms))
   let scheduled=0
   try{
     for(const speaker of speakers){
       if(!alive())break
       const target=speaker.id
       const phase=(mono()-started)%6000
       if($('sound').checked&&phase>1400)await sleep(6100-phase)
       if(!alive())break
       const out=$('speakerStatus');out.hidden=false;out.textContent='Checking '+speaker.label+'…'
       const call=async(action,extra={})=>{
         if(!alive())return {}
         const row={target,recording:true,foreground:true,mono:mono(),consent:'capture-timed-speaker-check-v1',...extra}
         const reply=await link.signal(action,row)
         if(alive())log(action,{target,mono:row.mono,ok:reply.ok,status:reply.status,requestId:reply.requestId,boxIn:reply.boxIn,boxOut:reply.boxOut,expectedArrivalUtcMs:reply.expectedArrivalUtcMs})
         return reply
       }
       const p=await call('speaker-prepare')
       if(!p.ok)continue
       const r=await call('speaker-send',{ticket:p.ticket})
       if(!r.ok)continue
       await sleep(3350)
       const result=await call('speaker-result',{requestId:r.requestId})
       if(result.status==='scheduled')scheduled++
     }
   }catch{if(alive())log('speaker-interrupted')}
   finally{
     if(session===id){cueBusy=false;if(alive())$('speakerStatus').textContent=scheduled+' of '+speakers.length+' speaker cues scheduled. Detection pending.'}
   }
 }
 let link,stream,rec,signal,wake,recording=false,closing=false,id,busy=false,started=0,tick,frame,events=[],motion=0,angles=0,frames=0
 let qualityReport=null,elapsed=0;let transferId=null,transferAt=0,transferBytes=0,transferRate=0;let state='loading',abort,interrupted=false,writing=true,hidden=false,queue=[],signalWarn=false,failed=false
 const log=(type,data={})=>{if(writing)events.push([type,mono(),data])}
 const status=(h,p)=>{$('head').textContent=h;$('desc').textContent=p}
 const warn=t=>{$('warn').textContent=t;$('warn').hidden=!t}
 function button(s,name,disabled=false){state=s;action.textContent=name;action.disabled=disabled;action.classList.toggle('stop',s==='recording')}
 const lock=v=>{busy=v;$('close').disabled=v}
 function release(){
   recording=false;$('speakerStatus').hidden=true;clearInterval(tick);abort?.abort();signal?.stop();signal=null
   if(frame!=null)video.cancelVideoFrameCallback?.(frame)
   for(const t of stream?.getTracks()||[])t.stop()
   stream=null;video.srcObject=null;video.hidden=true;$('scene').hidden=false;$('clock').hidden=true;$('preview').classList.remove('live')
   void wake?.release().catch(()=>{});wake=null
 }
 const dismiss=()=>{if(busy)return;closing=true;release();link?.close();dialog.close();host.remove()}
 dialog.oncancel=e=>{e.preventDefault();dismiss()};$('close').onclick=dismiss
 function draw(s){
   if(!s||closing)return
   if(transferId!==s.id){transferId=s.id;transferAt=performance.now();transferBytes=s.confirmed||0;transferRate=0}
   const t=performance.now(),dt=(t-transferAt)/1000,db=(s.confirmed||0)-transferBytes;if(db>0&&dt>=.25){const r=db/dt;transferRate=transferRate?transferRate*.75+r*.25:r;transferAt=t;transferBytes=s.confirmed||0}
   const rate=Number.isFinite(s.bytesPerSecond)&&s.bytesPerSecond>0?s.bytesPerSecond:transferRate;const remaining=Math.max(0,s.bytes-(s.confirmed||0)),eta=s.done&&rate>0?Math.ceil(remaining/rate):null;
   const route=s.transport==='direct'?'Direct to server':s.transport==='relay'?'Relay':'Uploading';
   $('transferNote').textContent=s.phase?'Transfer verified.':eta!=null&&remaining>0?route+' · about '+(eta>=60?Math.ceil(eta/60)+' min':eta+' sec')+' left · '+fmt(rate)+'/s':rate>0?route+' · '+fmt(rate)+'/s':recording?'Recording on this phone.':'Waiting for PC.';
   if(recording&&s.confirmed>0)void timedChecks(id)
   $('progress').hidden=false;$('amount').textContent=fmt(s.bytes)+' total';$('saved').textContent=fmt(s.confirmed||0)+' uploaded';$('bar').value=s.bytes?s.confirmed/s.bytes:0
   if(s.network==='retry')warn('Connection interrupted. Retrying from this phone.')
   else if(!failed)warn(signalWarn?'The timing chirp was unavailable.':'')
   if(s.phase){
     onSaved({id:s.id,phase:s.phase})
     lock(false);const partial=s.phase==='interrupted'
     if(qualityReport&&elapsed>0)$('quality').textContent=qualityLabel(qualityReport)+' input · '+(s.bytes*8/elapsed/1000).toFixed(1)+' Mbps saved';status(partial?'Partial capture saved':'Saved on your home server',partial?'The recording was interrupted. The home server has the received segments.':'Video and timing data arrived. Close to check map processing.')
     $('where').textContent='Room captures · '+s.id.slice(0,8)
     button('again','Capture another area')
   }else if(s.done&&s.bytes){lock(false);button('saving',s.fragments?'Sending · '+s.progress+' / '+s.fragments+' pieces':'Sending…',true);if(s.network==='retry')warn('Queued on this phone. Reopen Room capture to resume if you leave.')}else if(s.done&&!s.bytes){
     lock(false);status('No video recorded','The camera stopped before it supplied any video.');button('again','Try again')
   }
 }
 async function prepare(resume=false){
   $('resume').hidden=resume||!queue.length
   if(!resume&&queue.length){
     $('resume').textContent='Resume earlier upload · '+fmt(queue[0].bytes)
     $('resume').onclick=()=>{if(state==='ready')void prepare(true)}
   }
   if(resume&&queue.length){
     lock(true);$('options').hidden=true;status('Resuming transfer','Sending the saved recording. Keep housebot open. No new recording will start.');button('saving','Sending…',true)
     if(!await link.recover(queue.shift())){lock(false);await prepare()}
     return
   }
   if(!window.MediaRecorder||!navigator.mediaDevices?.getUserMedia)throw Error('Missing camera support')
   $('options').hidden=false;$('quality').hidden=true;$('progress').hidden=true;$('where').textContent='Private transfer to your home server'
   status('Scan the room','Walk slowly and capture the room from different angles.')
   button('ready','Start capture');lock(false)
 }
 async function init(){
   try{
     
     link=await roomLink({newClient,identity,notify:draw,clock:c=>log('clock',c)})
     queue=(await link.ready()).filter(r=>r.bytes>0).reverse()
     const available=await link.inventory().catch(()=>({devices:[]}))
     speakers=(available?.devices||[]).filter(q=>q.kind==='speaker'&&q.ready)
     $('speakerChoice').hidden=!speakers.length
     $('speakerNames').textContent=speakers.map(q=>q.label).join(' · ')
     $('speakers').checked=false;$('speakerStatus').hidden=true
     if(closing){link.close();return}
     await prepare()
   }catch{if(!closing){status('Capture unavailable','Check the home server connection, camera support and local browser storage.');lock(false);button('retry','Reconnect')}}
 }
 function track(){
   const opts={signal:abort.signal,passive:true}
   addEventListener('devicemotion',e=>{
     if(!e.acceleration&&!e.accelerationIncludingGravity&&!e.rotationRate)return
     const r=e.rotationRate
     const values=[three(e.acceleration),three(e.accelerationIncludingGravity),r?[r.alpha,r.beta,r.gamma]:null]
     if(values.flat().some(Number.isFinite)){motion++;log('motion',[e.timeStamp,e.interval,...values])}
   },opts)
   addEventListener('deviceorientation',e=>{
     if([e.alpha,e.beta,e.gamma].some(Number.isFinite)){angles++;log('orientation',[e.timeStamp,e.alpha,e.beta,e.gamma,e.absolute,e.webkitCompassHeading,e.webkitCompassAccuracy])}
   },opts)
 }
 function onVideo(t,m){
   if(!recording)return
   frames++;log('preview',[t,m.mediaTime,m.presentedFrames,m.expectedDisplayTime,m.captureTime,m.width,m.height])
   frame=video.requestVideoFrameCallback(onVideo)
 }
 function progress(){
   const n=Math.floor((mono()-started)/1000)
   $('clock').textContent=String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0')
   $('sensors').textContent=motion+' motion · '+angles+' orientation · '+(stream?.getAudioTracks().length?'Mic on':'Mic off')
 }
 function flush(data,extra={}){
   const row={...stamp(),...extra,events:events.splice(0)}
   return link.enqueue(row,data).catch(()=>{if(!failed){failed=true;warn('Local save failed. Check available storage.');stop(true)}})
 }
 function stop(problem=false){
   if(!recording)return
   interrupted||=problem;log('stop-request',{interrupted});recording=false
   if(rec.state!=='inactive')rec.stop()
   release();button('saving','Finishing…',true);status('Sending to your home server','Keep housebot open until the home server confirms the transfer.')
 }
 async function start(){
   $('resume').hidden=true;lock(true);button('opening','Opening camera…',true);warn('');failed=false;signalWarn=false;events=[];motion=angles=frames=0;interrupted=false;writing=true
   id=crypto.randomUUID();abort=new AbortController();qualityReport=null;elapsed=0;trialStarted=false;cueBusy=false
   const useMotion=$('motion').checked,light=false,sound=$('sound').checked,mic=$('mic').checked
   const permissions=useMotion?Promise.all([motionAccess('DeviceMotionEvent'),motionAccess('DeviceOrientationEvent')]):Promise.resolve(['off','off'])
   try{
     signal=signals({canvas:$('mark'),light,sound,log,onBlocked:()=>{signalWarn=true;warn('Sound unavailable. Video capture continues.')}})
     const allowed=await permissions
     try{stream=await navigator.mediaDevices.getUserMedia({video:videoOptions,audio:mic})}
     catch(e){if(!mic)throw e;stream=await navigator.mediaDevices.getUserMedia({video:videoOptions,audio:false})}
     if(mic&&!stream.getAudioTracks().length){throw Error('Microphone unavailable. Allow access or turn microphone recording off.')}
     video.hidden=false;$('scene').hidden=true;video.muted=true;video.srcObject=stream
     button('opening','Checking camera quality…',true)
     void video.play().catch(()=>{})
     const quality=qualityReport=await negotiate(stream.getVideoTracks()[0],video)
     rec=chooseRecorder(stream,quality)
     $('quality').textContent=qualityLabel(quality)+' input'
     $('quality').hidden=false
     const mime=rec.mimeType||'video/mp4'
     await link.start(id,mime)
     if(document.hidden||closing)throw Error('Return to Housebot before starting.')
     log('open',{speakerCheck:$('speakers').checked?speakers.map(q=>q.id):[],quality,utc:Date.now(),timeOrigin:performance.timeOrigin,mime,permissions:allowed,video:settings(stream.getVideoTracks()[0]),
       audio:settings(stream.getAudioTracks()[0]),screenAngle:screen.orientation?.angle??window.orientation,pose:null})
     if(useMotion)track()
     const opts={signal:abort.signal}
     for(const t of stream.getTracks()){
       for(const k of ['mute','unmute','ended'])t.addEventListener(k,()=>{log('track-'+k,{kind:t.kind});if(k==='ended')stop(true)},opts)
     }
     screen.orientation?.addEventListener?.('change',()=>log('rotation',screen.orientation.angle),opts)
     document.addEventListener('visibilitychange',()=>{log('visibility',document.visibilityState);if(document.hidden)stop(true)},opts)
     window.addEventListener('pagehide',()=>stop(true),opts)
     let emitted=mono();rec.ondataavailable=e=>{if(e.data.size)emitted=mono();if(e.data.size)void flush(e.data,{eventTime:e.timeStamp,timecode:e.timecode,mime:e.data.type})}
     rec.onstart=e=>log('recorder-start',{eventTime:e.timeStamp})
     rec.onerror=()=>stop(true)
     rec.onstop=async e=>{
       if(recording)stop(true)
       elapsed=mono()-started;log('recorder-stop',{eventTime:e.timeStamp,frames,motion,angles,elapsed})
       await flush(undefined,{end:true});writing=false
       try{if(failed)throw Error();await link.stop(interrupted)}
       catch{lock(false);status('Transfer incomplete','Reopen Room capture to recover queued video.');button('retry','Reconnect')}
     }
     $('options').hidden=true;$('scene').hidden=true;video.hidden=false;
     $('preview').classList.add('live');$('clock').hidden=false;$('progress').hidden=false
     $('amount').textContent='Waiting for video';$('saved').textContent='';$('bar').value=0;started=mono();rec.start(1000);recording=true;signal.start()
     if(video.requestVideoFrameCallback)frame=video.requestVideoFrameCallback(onVideo)
     void navigator.wakeLock?.request('screen').then(w=>{if(recording)wake=w;else void w.release()}).catch(()=>{})
     status('Recording',quality.reasons.includes('preview-cadence')||quality.reasons.includes('encoder-smoothness')?'Using a steadier frame rate. Keep this screen open.':'Move slowly and keep this screen open.');button('recording','Stop and save');progress()
     tick=setInterval(()=>{progress();if(mono()-emitted>1250&&rec.state==="recording"){try{rec.requestData()}catch{}}if(events.length>300)void flush(undefined,{telemetry:true})},500)
   }catch(e){release();lock(false);status('Capture did not start',e.name==='NotAllowedError'?'Allow camera access in your browser, then try again.':e.message||'Check camera permissions.');button('ready','Try again')}
 }
 action.onclick=()=>{
   if(state==='recording')stop()
   else if(state==='ready')void start()
   else if(state==='retry'||state==='again'){link?.close();button('loading','Checking connection…',true);void init()}
 }
 dialog.showModal()
 await init()
 return new Promise(resolve=>{if(closing)resolve();else dialog.addEventListener('close',resolve,{once:true})})
}
