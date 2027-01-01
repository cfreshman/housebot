// The transmitted receipt maps the spatial sequence to a measured phone draw
// interval. The camera itself establishes which optical word was displayed.
// Neither performance.now(), rAF nor transport receipt is an exposure timestamp.
import {phoneClockId} from './camera-clock-basis.mjs'

// OpenCV DICT_4X4_1000 canonical generated marker interior pixels, 2 bytes/ID.
// The large six-cell marker has a one-cell white quiet zone.
const bitmap=Uint8Array.from(atob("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"),c=>c.charCodeAt(0))
const cache=new Map()
export function permutation(tag){
 if(cache.has(tag))return cache.get(tag)
 const a=Array.from({length:1000},(_,i)=>i);let x=Math.imul(tag+1,0x9e3779b9)>>>0
 for(let i=999;i>0;i--){x^=x<<13;x^=x>>>17;x^=x<<5;x>>>=0;const j=x%(i+1);[a[i],a[j]]=[a[j],a[i]]}
 cache.set(tag,a);return a
}
export function markerId(tag,seq){return permutation(tag)[seq===0?0:((seq-1)%999)+1]}
export function word(tag,seq){
 const i=markerId(tag,seq)*2
 return Array.from({length:16},(_,k)=>(bitmap[i+(k>>3)]>>(7-(k&7)))&1)
}
export function paint(ctx,tag,seq){
 const u=ctx.canvas.width/8
 ctx.fillStyle='#fff';ctx.fillRect(0,0,8*u,8*u)
 ctx.fillStyle='#000';ctx.fillRect(u,u,6*u,6*u)
 const bits=word(tag,seq);ctx.fillStyle='#fff'
 for(let i=0;i<16;i++)if(bits[i])ctx.fillRect((2+i%4)*u,(2+Math.floor(i/4))*u,u,u)
}
const el=(name,cls,content)=>{
 const e=document.createElement(name);if(cls)e.className=cls
 if(content!=null)e.textContent=content
 return e
}
const icon=(body)=>{const s=document.createElementNS('http://www.w3.org/2000/svg','svg');s.setAttribute('viewBox','0 0 24 24');s.setAttribute('aria-hidden','true');s.innerHTML=body;return s}
const lens='<rect x="2" y="6" width="20" height="15" rx="4"/><path d="M8 6l2-3h4l2 3"/><circle cx="12" cy="13" r="4"/>'
const mark='<path d="M5 12l5 5L20 7"/>'
const ms=n=>Number(n).toFixed(1)+' ms'
const title=id=>id.replace(/[-_]+/g,' ').replace(/\b\w/g,m=>m.toUpperCase())

export function cameraSync({keys,send}){
 const open=document.getElementById('openCameraSync')
 if(!open)return {receive(){},stop(){}}
 const panel=el('dialog','optClock');panel.id='opticalClock';panel.setAttribute('aria-label','Camera sync')
 const layout=el('div','ocLayout'),head=el('div','ocTop'),back=el('button','ocBack','Close')
 back.type='button';head.append(el('h2','','Camera sync'),back)
 const info=el('section','ocInfo'),hint=el('p'),lead=el('h3')
 info.append(lead,hint);lead.setAttribute('aria-live','polite')
 const target=el('div','ocTarget'),canvas=el('canvas')
 canvas.width=canvas.height=192;canvas.setAttribute('aria-label','Optical timing pattern')
 const ctx=canvas.getContext('2d',{alpha:false})
 const preview=el('div','ocPreview')
 preview.append(icon('<path d="M2 8V4a2 2 0 0 1 2-2h4M16 2h4a2 2 0 0 1 2 2v4M22 16v4a2 2 0 0 1-2 2h-4M8 22H4a2 2 0 0 1-2-2v-4"/><circle cx="12" cy="12" r="6"/><path d="M12 8v4l3 2"/>'))
 target.append(canvas,preview)
 const cards=el('div','ocCards'),status=el('p','ocNote'),button=el('button','ocAction'),output=el('div','ocResult')
 button.type='button';status.setAttribute('role','status')
 layout.append(head,info,target,output,cards,status,button);panel.append(layout);document.body.append(panel)
 let run=null,mode='closed',raf,interval,wake,front=[],lastUpdate=0,stamp='',serial=-1,frame=0
 let rows=[],last=null,lockId=0
 async function keepScreen(){
  const token=++lockId
  try{
   const w=await navigator.wakeLock?.request('screen')
   if(token===lockId)wake=w
   else await w?.release()
  }catch{}
 }
 function stopClock(){
   cancelAnimationFrame(raf);clearInterval(interval);lockId++
   if(wake)void wake.release().catch(()=>{})
   wake=null;rows=[];last=null
 }
 function draw(){
   if(mode!=='scan'||!run)return
   const start=performance.now()
   if(run.phase!=='timing'){
     if(last){rows.push([...last,Math.round(start*100)/100]);last=null}
     paint(ctx,run.tag,0)
   }else if(!last||start-last[1]>=12){
     if(frame>=1048575){pause('The pattern completed its sequence. Start a fresh measurement.');return}
     if(last)rows.push([...last,Math.round(start*100)/100])
     if(rows.length>200)rows=rows.slice(-200)
     paint(ctx,run.tag,++frame)
     last=[frame,Math.round(start*100)/100,Math.round(performance.now()*100)/100]
   }
   raf=requestAnimationFrame(draw)
 }
 async function message(op,r=run){
   if(!r||r.owner!==keys())return
   const envelope=await r.owner.seal({kind:'opticalClock',body:'Camera sync',session:r.id,origin:r.origin,tag:r.tag,selectedCamera:r.selectedCamera||null,phase:r.phase||'acquire',expectedCameras:r.available||[],op,rows:op==='run'?rows.slice():[]})
   if((op==='close'||run===r)&&r.owner===keys())await send(envelope)
 }
 function finish(){
   const old=run;run=null;stopClock()
   if(old)void message('close',old).catch(()=>{})
 }
 function show(next,heading,help,label,note){
   mode=next;panel.dataset.mode=next
   lead.textContent=heading;hint.textContent=help
   button.textContent=label;status.textContent=note;button.disabled=false
   canvas.hidden=next!=='scan';preview.hidden=next!=='intro'
   target.hidden=canvas.hidden&&preview.hidden
   output.hidden=next!=='result'
   layout.scrollTop=0
 }
 function pause(why){
   finish()
   show('paused','Measurement paused',why,'Start again','No partial result was applied.')
 }
 function renderCards(list){
   const sig=JSON.stringify(list);if(stamp===sig)return
   stamp=sig
   cards.replaceChildren(...list.map(c=>{
    const row=el('div','ocRow'),name=el('div','ocName'),level=el('span','ocValue')
    name.append(icon(c.fit?mark:lens),el('strong','',title(c.id)))
    level.textContent=c.fit?'Measured':mode==='scan'&&run?.selectedCamera!==c.id?'Next':!c.ready?c.reason:mode==='scan'?(c.count?Math.floor(c.progress*100)+'%':c.acquired?'Acquired':'Waiting'):'Ready'
    row.append(name,level)
    if(c.fit||mode==='scan'){
      const progress=el('progress');progress.max=1;progress.value=c.progress||0;progress.setAttribute('aria-label',title(c.id)+' progress')
      row.append(progress)
       const meta=c.fit ? c.count+' reads · '+c.fit.heldOut+' held out · ±'+ms(c.fit.empiricalHalfWidthMs) :
        c.count ? c.count+(c.count===1?' read · ':' reads · ')+c.reason : c.ready?'Show the whole square':'Waiting for a fresh frame'
      row.append(el('small','',meta))
    }
    row.classList.toggle('ocDone',!!c.fit);return row
   }))
 }
 function begin(){
   finish()
   if(!keys()){pause('Reconnect to your paired computer first.');return}
   const phone=phoneClockId()
   run={owner:keys(),origin:phone.timeOriginMs,id:crypto.randomUUID(),tag:crypto.getRandomValues(new Uint16Array(1))[0]&4095,selectedCamera:null,phase:'acquire',available:[]}
   lastUpdate=performance.now();stamp='';serial=-1;front=[];frame=0;cards.replaceChildren()
   show('intro','Match your cameras','Turn this screen toward each camera in turn. Keep the whole marker visible. No need to center it.','Start sync','Finding cameras on your paired computer…')
   button.disabled=true
   const tick=()=>{
     if(!run)return
     if(performance.now()-lastUpdate>14000||keys()!==run.owner){pause('The link to your computer was interrupted. Reconnect and try again.');return}
     void message(mode==='scan'?'run':'open').catch(()=>{if(run)status.textContent='Reconnecting to your computer…'})
   }
   tick();interval=setInterval(tick,620)
 }
 function result(r){
   finish()
   const within=r.quality==='within',single=r.quality==='single'
   show('result',single?'One camera measured':within?'Within one frame on this test':'Timing is uncertain',
    single?'A second camera is needed for a relative measurement.':within?'The two sets of timing samples agree within 33.3 ms on the phone timeline.':'The test could not establish a one-frame match. Try again with the phone closer and steady.',
    'Measure again','Saved on your computer. No changes were made to camera clocks or tracking.')
   output.replaceChildren()
   for(const p of r.pairs){
     const row=el('article',p.withinFrame?'':'caution')
     row.append(el('strong','',title(p.source)+' to '+title(p.reference)),el('b','','±'+ms(p.empiricalHalfWidthMs)),el('small','','Timing check · '+(p.withinFrame?'within 33.3 ms':'over 33.3 ms')))
     if(Number.isFinite(p.changeFromReceiptMs))row.append(el('small','','Estimated shift from packet timing · '+(p.changeFromReceiptMs>=0?'+':'')+ms(p.changeFromReceiptMs)))
    output.append(row)
   }
   output.append(el('p','','This measures the visible pattern against video timestamps. Screen delay and camera exposure timing remain unverified.'))
 }
 function receive(m){
   if(!run||run.owner!==keys()||m.session!==run.id||!Number.isSafeInteger(m.seq)||m.seq<=serial||!Array.isArray(m.cameras))return
   serial=m.seq;lastUpdate=performance.now()
   front=m.cameras;renderCards(front)
   if(m.result){result(m.result);return}
   if(m.error){pause(m.error);return}
   if(!run.selectedCamera&&front.some(c=>c.ready)){
     run.available=front.filter(c=>c.ready).map(c=>c.id)
     run.selectedCamera=run.available[0];run.phase='acquire';void message(mode==='scan'?'run':'open').catch(()=>{})
   }
   const selected=front.find(c=>c.id===run.selectedCamera),ok=m.selectedCamera===run.selectedCamera&&!!selected?.ready
   if(mode==='intro'){
     button.disabled=!ok
     button.textContent=ok?'Start sync':'Preparing camera'
     status.textContent=ok?'Ready in Linear. Only the screen is used.':selected?'Switching '+title(selected.id)+' to Linear: '+selected.reason:'Finding cameras on your paired computer.'
   }else if(mode==='scan'&&selected){
     if(selected.fit){
       const next=run.available.find(id=>id!==selected.id&&!front.find(c=>c.id===id)?.fit)
       if(next){run.selectedCamera=next;run.phase='acquire';lead.textContent='Show '+title(next)+' the marker';hint.textContent='The previous camera has been measured. Preparing the next camera in Linear.';status.textContent='Switching lenses. Keep the square visible.';void message('run').catch(()=>{})}
     }else if(!ok){
       run.phase='acquire';lead.textContent='Preparing '+title(selected.id);hint.textContent='Waiting for a fresh Linear video frame.';status.textContent=selected.reason
     }else if(!selected.acquired){
       run.phase='acquire';lead.textContent='Show '+title(selected.id)+' the marker';hint.textContent='Keep the whole marker visible. No need to center it.';status.textContent=selected.recognitionCount?'Marker seen. Confirming a second frame.':'Looking for the static marker.'
     }else{
       if(run.phase!=='timing'){run.phase='timing';void message('run').catch(()=>{})}
       lead.textContent='Hold steady for '+title(selected.id);hint.textContent='Marker acquired. Reading the timing sequence.';status.textContent=selected.count?'Checking later frames.':selected.reason
     }
   }
 }
 button.onclick=()=>{
   if(mode==='intro'&&run){
     front=front.filter(c=>c.ready)
     show('scan','Show '+title(front[0].id)+' the square','Face the screen toward the lens. Keep the entire square in view.','Stop','Waiting for the first code…')
     stamp='';renderCards(front);void keepScreen();draw();void message('run').catch(()=>{})
   }else if(mode==='scan'){pause('The pattern has stopped. Repeat the test when ready.')}
   else begin()
 }
 open.onclick=()=>{if(!panel.open)panel.showModal();begin()}
 back.onclick=()=>{finish();panel.close()}
 panel.addEventListener('close',()=>{finish();mode='closed'})
 const interrupted=()=>{if(run)pause('Keep Companion visible for the whole test so both cameras use the same phone clock.')}
 document.addEventListener('visibilitychange',()=>{if(document.hidden)interrupted()})
 window.addEventListener('pagehide',interrupted)
 return {receive,stop:()=>{finish();if(panel.open)panel.close()}}
}
