const valid=/^#sensor=([A-Za-z0-9_-]{43})$/
export function installSensorApproval({request,decodeQR}){
 const dialog=document.createElement('dialog')
 dialog.id='approveSensor'
 dialog.style.cssText='width:min(390px,calc(100% - 28px));max-height:90dvh;overflow:auto;box-sizing:border-box;padding:20px;border:1px solid #3d4543;border-radius:20px;color:#f5f7f6;background:#121614;font:16px/1.4 system-ui,sans-serif;box-shadow:0 12px 60px #000b;margin:auto'
 dialog.innerHTML='<style>#approveSensor::backdrop{background:#000b}#approveSensor[open]{animation:pairEnter .2s ease-out}@keyframes pairEnter{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}#approveSensor button{min-height:46px;padding:0 16px;border:1px solid #4b5350;border-radius:12px;font:600 16px system-ui;color:#fff;background:#232825;flex:1}#approveSensor button[data-ok]{background:#a8e6cc;color:#081f16}#approveSensor [hidden]{display:none!important}#approveSensor video{display:block;width:100%;max-height:45dvh;object-fit:contain;border-radius:12px;background:black}</style><h2 style="font:600 23px system-ui;margin:0 0 12px">Pair a sensor</h2><video playsinline muted hidden></video><p role="status"></p><strong style="display:block;text-align:center;letter-spacing:.1em;font:600 26px monospace;margin:14px auto"></strong><div style="display:flex;gap:10px"><button type="button" data-cancel>Cancel</button><button type="button" data-ok hidden>Approve</button></div>'
 document.body.append(dialog)
 const q=s=>dialog.querySelector(s),v=q('video'),status=q('p'),ok=q('[data-ok]'),cancel=q('[data-cancel]'),tag=q('strong')
 let generation=0,stream,expiry
 function stop(){++generation;clearTimeout(expiry);stream?.getTracks().forEach(t=>t.stop());stream=null;v.pause();v.srcObject=null;v.hidden=true;ok.hidden=true;ok.disabled=false;cancel.textContent='Cancel';tag.textContent=''}
 function show(){stop();if(!dialog.open)dialog.showModal();return generation}
 function close(){stop();dialog.close()}
 cancel.onclick=close;dialog.oncancel=stop
 window.addEventListener('pagehide',close)
 document.addEventListener('visibilitychange',()=>{if(document.hidden&&stream)close()})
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
  const key=show();status.textContent='Point your phone at the QR on the sensor.'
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
 return {scan,fromLink}
}
