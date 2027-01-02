const valid=/^#sensor=([A-Za-z0-9_-]{43})$/
// Reuses the owner request queue. Never poll outside the active displayed invitation.
export function createPhoneInviteController({request,showState,ding,now=Date.now,schedule=setTimeout,unschedule=clearTimeout}){
 let generation=0,timer=null
 function stop(){generation++;unschedule(timer);timer=null}
 async function start(scope,target){
  stop();const gen=generation;showState('preparing')
  try{
   const invite=await request('pair.invite.issue',{scope,target})
   if(gen!==generation)return
   if(!invite?.id||typeof invite.url!=='string'||invite.expiresAt<=now())throw Error('Pairing unavailable')
   await showState('waiting',invite)
   if(gen!==generation)return
   const poll=async()=>{
    if(gen!==generation)return
    if(now()>=invite.expiresAt){stop();showState('expired');return}
    try{
     const ack=await request('pair.invite.status',{id:invite.id})
     if(gen!==generation)return
     if(ack?.id===invite.id&&ack.status==='scanned'&&now()<invite.expiresAt){stop();showState('scanned');ding();return}
     if(ack?.status==='unavailable'){stop();showState('expired');return}
    }catch{if(gen!==generation)return}
    if(gen===generation)timer=schedule(poll,700)
   }
   timer=schedule(poll,0)
  }catch{if(gen===generation){stop();showState('unavailable')}}
 }
 return {start,stop}
}
export function installSensorApproval({request,decodeQR,inviteTarget='public'}){
 const dialog=document.createElement('dialog')
 dialog.id='approveSensor'
 dialog.style.cssText='width:min(390px,calc(100% - 28px));max-height:90dvh;overflow:auto;box-sizing:border-box;padding:20px;border:1px solid #3d4543;border-radius:20px;color:#f5f7f6;background:#121614;font:16px/1.4 system-ui,sans-serif;box-shadow:0 12px 60px #000b;margin:auto'
 dialog.innerHTML='<style>#approveSensor::backdrop{background:#000b}#approveSensor[open]{animation:pairEnter .2s ease-out}@keyframes pairEnter{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}#approveSensor button{min-height:46px;padding:0 16px;border:1px solid #4b5350;border-radius:12px;font:600 16px system-ui;color:#fff;background:#232825;flex:1}#approveSensor button[data-ok]{background:#a8e6cc;color:#081f16}#approveSensor [hidden]{display:none!important}#approveSensor video{display:block;width:100%;max-height:45dvh;object-fit:contain;border-radius:12px;background:black}</style><h2 style="font:600 23px system-ui;margin:0 0 12px">Pair a sensor</h2><video playsinline muted hidden></video><canvas aria-label="Pairing QR" hidden style="display:block;width:min(100%,300px);height:auto;margin:12px auto"></canvas><div data-invite-options hidden style="display:flex;gap:10px;flex-direction:column"><button type="button" data-sensor>Sensor</button><button type="button" data-app>Housebot or Harness app</button></div><p role="status"></p><strong style="display:block;text-align:center;letter-spacing:.1em;font:600 26px monospace;margin:14px auto"></strong><div style="display:flex;gap:10px"><button type="button" data-cancel>Cancel</button><button type="button" data-ok hidden>Approve</button></div>'
 document.body.append(dialog)
 const q=s=>dialog.querySelector(s),v=q('video'),status=q('p'),ok=q('[data-ok]'),cancel=q('[data-cancel]'),tag=q('strong')
 const canvas=q('canvas'),options=q('[data-invite-options]'),title=q('h2')
 let generation=0,stream,expiry,audio=null,scanDings=new Set()
 function unlock(){try{audio??=new (window.AudioContext||window.webkitAudioContext)();void audio.resume().catch(()=>{})}catch{}}
 function ding(){if(audio?.state!=='running')return;try{const o=audio.createOscillator(),g=audio.createGain(),t=audio.currentTime;o.type='sine';o.frequency.value=880;g.gain.setValueAtTime(0,t);g.gain.linearRampToValueAtTime(.07,t+.015);g.gain.exponentialRampToValueAtTime(.001,t+.16);o.connect(g);g.connect(audio.destination);o.start(t);o.stop(t+.17)}catch{}}
 async function paintInvite(state,invite){
  if(state==='preparing'){status.textContent='Preparing pairing QR.';return}
  if(state==='waiting'){
   const key=generation,{qrcode}=await import('/housebot/sensor/pair-code.mjs');if(key!==generation)return
   const qr=qrcode(0,'M');qr.addData(invite.url,'Byte');qr.make();const n=qr.getModuleCount(),z=8;canvas.width=canvas.height=(n+8)*z
   const g=canvas.getContext('2d');g.fillStyle='#fff';g.fillRect(0,0,canvas.width,canvas.height);g.fillStyle='#000';for(let y=0;y<n;y++)for(let x=0;x<n;x++)if(qr.isDark(y,x))g.fillRect((x+4)*z,(y+4)*z,z,z)
   canvas.hidden=false;status.textContent='Scan this QR on the other device.';return
  }
  canvas.hidden=true;canvas.width=canvas.height=0
  status.textContent=state==='scanned'?'QR scanned. Continue on the other device.':state==='expired'?'QR expired. Show a new code to pair.':'Pairing unavailable. Try again.';cancel.textContent='Close'
 }
 const inviteController=createPhoneInviteController({request,showState:paintInvite,ding})
 function stop(){++generation;inviteController.stop();canvas.hidden=true;canvas.width=canvas.height=0;options.hidden=true;title.textContent='Pair a sensor';clearTimeout(expiry);stream?.getTracks().forEach(t=>t.stop());stream=null;v.pause();v.srcObject=null;v.hidden=true;ok.hidden=true;ok.disabled=false;cancel.textContent='Cancel';tag.textContent=''}
 function show(){stop();if(!dialog.open)dialog.showModal();return generation}
 function close(){stop();dialog.close()}
 cancel.onclick=close;dialog.oncancel=stop
 window.addEventListener('pagehide',close)
 document.addEventListener('visibilitychange',()=>{if(document.hidden&&dialog.open)close()})
 function showQR(){unlock();show();title.textContent='Show pairing QR';status.textContent='What are you pairing?';options.hidden=false}
 for(const [selector,scope] of [['[data-sensor]','housebot-sensor'],['[data-app]','housebot-app']])q(selector).onclick=()=>{unlock();options.hidden=true;void inviteController.start(scope,inviteTarget)}
 async function inspect(id){
  const key=show();status.textContent='Checking this sensor…'
  const fail=()=>{if(key!==generation)return;ok.hidden=true;status.textContent='This code is unavailable or expired. Show a new code on the sensor and scan again.';cancel.textContent='Close'}
  try{
   let r
   for(let i=0;i<3;i++){
    r=await request('sensor.enroll.inspect',{id})
    if(key!==generation)return
    if(r?.status==='waiting')break
    if(i<2)await new Promise(r=>setTimeout(r,550))
   }
   if(r?.status!=='waiting'||r.expiresAt<=Date.now())return fail()
   if(!scanDings.has(id)){scanDings.add(id);setTimeout(()=>scanDings.delete(id),Math.max(0,r.expiresAt-Date.now()));ding()}
   const until=r.expiresAt;expiry=setTimeout(fail,Math.max(0,until-Date.now()))
   status.textContent='Allow this device to join Housebot as a sensor? Approve only if this code matches the device in front of you.'
   tag.textContent=id.slice(0,6);ok.hidden=false
   ok.onclick=async()=>{
    if(key!==generation||ok.disabled||Date.now()>=until)return fail()
    ok.disabled=true;cancel.disabled=true;status.textContent='Approving sensor…'
    try{
     let result
     for(let i=0;i<5;i++){
      if(key!==generation||Date.now()>=until)return fail()
      result=await request('sensor.enroll.approve',{id})
      if(result?.status!=='connecting')break
      await new Promise(r=>setTimeout(r,450))
     }
     if(key!==generation)return
     if(result?.status!=='approved')return fail()
     clearTimeout(expiry);ok.hidden=true;cancel.textContent='Done';status.textContent='Sensor approved. It can now connect.'
    }catch{fail()}finally{cancel.disabled=false}
   }
  }catch{fail()}
 }
 async function scan(){
  unlock();const key=show();status.textContent='Point your phone at the QR on the sensor.'
  try{
   const s=await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:'environment'},width:{ideal:1280}}})
   if(generation!==key||document.hidden){s.getTracks().forEach(t=>t.stop());return}
   stream=s;v.srcObject=s;v.muted=true;v.hidden=false
   await v.play();const decode=await decodeQR(),c=document.createElement('canvas'),context=c.getContext('2d',{willReadFrequently:true})
   while(generation===key){
    await new Promise(r=>setTimeout(r,120))
    if(key!==generation||v.readyState<2||!v.videoWidth)continue
    const scale=Math.min(1,960/Math.max(v.videoWidth,v.videoHeight)),w=c.width=Math.round(v.videoWidth*scale),h=c.height=Math.round(v.videoHeight*scale)
    context.drawImage(v,0,0,w,h)
    const raw=decode(context.getImageData(0,0,w,h).data,w,h,{inversionAttempts:'attemptBoth'})?.data
    if(!raw)continue
    let u;try{u=new URL(raw)}catch{continue}
    const id=u.origin===location.origin&&u.pathname==='/housebot/'&&!u.search&&!u.username&&!u.password&&valid.exec(u.hash)?.[1]
    if(id)return inspect(id)
    status.textContent='Scan the QR on the Housebot sensor screen.'
   }
  }catch{if(key===generation){stop();status.textContent='Allow camera access to scan, or use your phone’s Camera app to open the sensor code.'}}
 }
 function fromLink(){const id=valid.exec(location.hash)?.[1];if(!id)return;history.replaceState(null,'',location.pathname);void inspect(id)}
 window.addEventListener('hashchange',fromLink)
 return {scan,showQR,fromLink}
}
