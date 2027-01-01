import {identity} from '/keys.mjs'
import {put} from '/store.mjs'
import {qrcode} from './pair-code.mjs'
const $=id=>document.getElementById(id)
const b64=b=>btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')
const pause=ms=>new Promise(r=>setTimeout(r,ms))
let session=null
function draw(id){
 const qr=qrcode(0,'M');qr.addData(location.origin+'/housebot/#sensor='+id,'Byte');qr.make()
 const c=$('sensorQR'),n=qr.getModuleCount(),z=9
 c.width=c.height=(n+8)*z
 const g=c.getContext('2d');g.fillStyle='#fff';g.fillRect(0,0,c.width,c.height);g.fillStyle='#000'
 for(let y=0;y<n;y++)for(let x=0;x<n;x++)if(qr.isDark(y,x))g.fillRect((x+4)*z,(y+4)*z,z,z)
 c.hidden=false
}
function attempt(run,payload){
 return new Promise(resolve=>{
  const ws=run.ws=new WebSocket(location.origin.replace(/^http/,'ws')+'/realtime/v1?lane=housebot')
  let done=false
  const finish=v=>{if(done)return;done=true;clearTimeout(t);ws.close();resolve(v)}
  const t=setTimeout(()=>finish(null),11000)
  ws.onopen=()=>{if(run!==session||Date.now()>=payload.expiresAt)return finish(null);ws.send(JSON.stringify(payload))}
  ws.onmessage=e=>{try{const m=JSON.parse(e.data);finish(m.type==='ready'&&m.viewerId&&m.credential&&m.desk?m:null)}catch{finish(null)}}
  ws.onerror=ws.onclose=()=>finish(null)
 })
}
export function stopDisplayPair(){
 const old=session;session=null
 if(old){clearInterval(old.tick);old.ws?.close()}
 const c=$('sensorQR');if(c){c.hidden=true;c.width=c.height=1}
}
export async function displayPair(connected){
 stopDisplayPair()
 const run=session={},text=$('qrTime')
 $('replaceQR').hidden=true;$('pairTag').textContent='';text.textContent='Preparing device code…'
 try{
  const self=await identity(),nonce=b64(crypto.getRandomValues(new Uint8Array(32))),expiresAt=Date.now()+120000
  const id=b64(await crypto.subtle.digest('SHA-256',new TextEncoder().encode([self.pk,nonce,expiresAt].join('\n'))))
  if(run!==session)return
  draw(id);$('pairTag').textContent=id.slice(0,6)
  function tick(){
   if(run!==session)return
   const left=Math.max(0,Math.ceil((expiresAt-Date.now())/1000))
   if(!left){stopDisplayPair();text.textContent='This code expired.';$('replaceQR').hidden=false;$('pairTag').textContent='';return}
   text.textContent='Expires in '+Math.floor(left/60)+':'+String(left%60).padStart(2,'0')
  }
  run.tick=setInterval(tick,500);tick()
  const payload={type:'pair',flow:'display-v1',scope:'housebot-sensor',nonce,pk:self.pk,expiresAt}
  while(session===run&&Date.now()<expiresAt){
   const begin=Date.now(),m=await attempt(run,payload)
   if(session!==run||Date.now()>=expiresAt)return
   if(m){
    stopDisplayPair();text.textContent='Approved. Connecting…'
    await put('housebotIpadSensorDeviceV2',{privateKey:self.privateKey,pk:self.pk,viewerId:m.viewerId,credential:m.credential,desk:m.desk})
    await connected();return
   }
   await pause(Date.now()-begin<1500?2400:150)
  }
 }catch{
  if(session&&session!==run)return
  stopDisplayPair();text.textContent='Could not prepare pairing. Try a new code.';$('replaceQR').hidden=false
 }
}
