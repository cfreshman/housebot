import {channel,decode,encode} from '../../packages/wire/identity.mjs'
import {sealFrame,openFrame} from '../../packages/devices/browser/sensor-protocol.mjs'
import {cameraProducer,microphoneProducer} from '../../packages/devices/browser/producers.mjs'
import {btn,esc} from '../../packages/ui/components.mjs'
import {post} from '../../packages/enrollment/http.mjs'

export async function publishControls(root,record,capabilities){
 const inputs=capabilities.filter(c=>['camera','microphone'].includes(c.kind))
 if(!inputs.length)return
 const auth={credential:record.credential,viewerId:record.viewerId}
 const keys=await channel(record,record.desk,'phone',record.viewerId)
 const send=async(meta,body)=>{
   const id=crypto.randomUUID()
   const frame=encode(await sealFrame(keys,id,'request',meta,body))
   const r=await post('/api/device',{op:'media.sample',auth,input:{frame}})
   const reply=await openFrame(keys,decode(r.frame),'response','pc')
   if(reply.id!==id)throw Error('Inconsistent sample receipt')
   return reply.meta
 }
 root.innerHTML=`<p>Start only the inputs you want this home to receive. Keep this screen open. Endpoints stop when you leave this page.</p>${inputs.map((c,i)=>`<section class="section stack">
 <h2>${esc(c.key)}</h2><label>Browser input<select id="input-${i}"></select></label>
 ${c.kind==='camera'?'<video muted playsinline autoplay hidden style="width:100%"></video>':''}
 <p role="status">Off</p>${btn('start','Start '+c.kind,c.kind==='camera'?'camera':'mic','primary')}</section>`).join('')}`
 const devices=await navigator.mediaDevices.enumerateDevices()
 for(const [i,cap] of inputs.entries()){
  const section=root.querySelectorAll('section')[i],button=section.querySelector('button')
  const picker=section.querySelector('select'),status=section.querySelector('[role=status]'),video=section.querySelector('video')
  const kind=cap.kind==='camera'?'videoinput':'audioinput'
  const matches=devices.filter(d=>d.kind===kind)
  for(const [n,d] of matches.entries())picker.add(new Option(d.label||cap.kind+' '+(n+1),d.deviceId))
  if(!matches.length)picker.add(new Option('Browser default',''))
  picker.selectedIndex=Math.min(picker.options.length-1,inputs.slice(0,i).filter(a=>a.kind===cap.kind).length)
  let stream,producer,epoch=0,running=false
  const sourceId=cap.sourceId
  function stop(note='Off'){
    epoch++;producer?.close();producer=null
    for(const t of stream?.getTracks()??[])t.stop()
    stream=null
    if(video){video.srcObject=null;video.hidden=true}
    if(running)void post('/api/device',{op:'media.stop',auth,input:{sourceId}}).catch(()=>{})
    running=false;button.disabled=false;picker.disabled=false
    button.textContent='Start '+cap.kind;button.className='button primary';status.textContent=note
  }
  button.onclick=async()=>{
   if(running)return stop()
   const attempt=++epoch
   button.disabled=picker.disabled=true
   status.textContent='Opening input…'
   try{
     const device=picker.value?{deviceId:{exact:picker.value}}:{}
     const capture=await navigator.mediaDevices.getUserMedia(video?{video:device,audio:false}:{video:false,audio:device})
     if(epoch!==attempt){capture.getTracks().forEach(t=>t.stop());return}
     stream=capture;running=true
     stream.getTracks().forEach(t=>t.addEventListener('ended',()=>stop('Input ended'),{once:true}))
     const opts={stream,sourceId,send,onReceipt:r=>{
       if(epoch===attempt)status.textContent='Received · '+(r.sequence+1)+' · '+new Date(r.receivedAt).toLocaleTimeString()
     },onError:e=>{if(epoch===attempt)stop(e.message)}}
     if(video){video.hidden=false;video.srcObject=stream;await video.play()}
     const worker=video?cameraProducer({...opts,video}):await microphoneProducer(opts)
     if(epoch!==attempt){worker.close();return}
     producer=worker;button.textContent='Stop '+cap.kind;button.className='button danger'
     button.disabled=false;status.textContent='Waiting for receipt…'
   }catch(e){if(attempt===epoch)stop(e.message)}
  }
  window.addEventListener('pagehide',()=>stop(),{once:true})
 }
}
