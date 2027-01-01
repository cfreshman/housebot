// The transmitted receipt maps the spatial sequence to a measured phone draw
// interval. The camera itself establishes which optical word was displayed.
// Neither performance.now(), rAF nor transport receipt is an exposure timestamp.
import {phoneClockId} from './camera-clock-basis.mjs'

export function word(tag,seq){
 const gray=seq^(seq>>>1)
 const head=13*2**32+tag*2**20+gray
 let crc=0
 for(let bit=35;bit>=0;bit--){
  const top=crc>>>11
  crc=((crc<<1)&4095)^((top^(Math.floor(head/2**bit)&1))?0x80f:0)
 }
 const encoded=head*4096+crc
 return Array.from({length:48},(_,i)=>Math.floor(encoded/2**(47-i))&1)
}

export function paint(ctx,tag,seq){
 const unit=ctx.canvas.width/18
 ctx.fillStyle='#fff';ctx.fillRect(0,0,18*unit,18*unit)
 ctx.fillStyle='#000';ctx.fillRect(unit,unit,16*unit,16*unit)
 ctx.fillStyle='#fff';ctx.fillRect(2*unit,2*unit,14*unit,14*unit)
 const bits=word(tag,seq)
 ctx.fillStyle='#000'
 for(let b=0;b<3;b++)for(let i=0;i<48;i++){
   if(!(bits[i]^(b&1)))ctx.fillRect((3+i%12)*unit,(3+b*4+Math.floor(i/12))*unit,unit,unit)
 }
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
 canvas.width=canvas.height=180;canvas.setAttribute('aria-label','Optical timing pattern')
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
   if(!last||start-last[1]>=12){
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
   const envelope=await r.owner.seal({kind:'opticalClock',body:'Camera sync',session:r.id,origin:r.origin,tag:r.tag,op,rows:op==='run'?rows.slice():[]})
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
    level.textContent=!c.ready?c.reason:c.fit?'Measured':mode==='scan'?(c.count?Math.floor(c.progress*100)+'%':'Waiting'):'Ready'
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
   run={owner:keys(),origin:phone.timeOriginMs,id:crypto.randomUUID(),tag:crypto.getRandomValues(new Uint16Array(1))[0]&4095}
   lastUpdate=performance.now();stamp='';serial=-1;front=[];frame=0;cards.replaceChildren()
   show('intro','Match your cameras','Turn this screen toward each camera in turn. Keep the full square visible near the center of the image.','Start sync','Finding cameras on your paired computer…')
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
   const ok=front.some(c=>c.ready)
   if(mode==='intro'){
     button.disabled=!ok
     button.textContent=ok&&front.some(c=>!c.ready)?'Measure available cameras':'Start sync'
     status.textContent=ok?(front.some(c=>!c.ready)?'Only ready cameras will be measured.':'Only the screen is used. No microphone or phone camera.'):front.length?'Waiting for camera clocks…':'Looking for feeds with video timestamps…'
   }else if(mode==='scan'){
     const c=front.find(v=>!v.fit)
     if(c){
       lead.textContent=c.count?'Hold steady for '+title(c.id):'Show '+title(c.id)+' the square'
       hint.textContent=c.count?'Keep the screen still until the check appears.':'Face the screen toward the lens. Fill about a third of its view.'
       status.textContent=!c.ready?'Waiting for '+title(c.id)+' · '+c.reason:c.count?'Checking the timing of later frames.':'If it stays at zero, move closer or turn up brightness.'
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
 const interrupted=()=>{if(run)pause('Keep Housebot visible for the whole test so both cameras use the same phone clock.')}
 document.addEventListener('visibilitychange',()=>{if(document.hidden)interrupted()})
 window.addEventListener('pagehide',interrupted)
 return {receive,stop:()=>{finish();if(panel.open)panel.close()}}
}
