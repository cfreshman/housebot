// A suggestion is never an assignment. Only an explicit alternate click changes
// the captured manual destination; all failures and the deadline select default.
export const directRecipient=row=>!!row&&!row.readOnly&&!row.disabled&&!row.offline&&!row.localOnly&&typeof row.key==='string'&&/^(?:coordinator$|(?:worker|mac|pi|local)\/)/.test(row.key)
export const cloudRecipient=row=>directRecipient(row)&&!row.localModel&&!/^(?:local|runtime)\//.test(row.key)&&!['th-local-llama','th-mac-neutrino','ollama','llama.cpp','mlx'].includes(row.provider)
export const eligibleManualCheck=({row,body,enabled,reply,voiceProfile})=>enabled===true&&cloudRecipient(row)&&typeof body==='string'&&!!body.trim()&&!reply&&!voiceProfile&&!/(?:^|\s)@[^\s]/.test(body)
export function createRecipientCheck({send,clock=Date.now,delay=setTimeout,cancel=clearTimeout,timeout=10000}){
 const waits=new Map()
 function check(channel,selected,body,dictated){
  if(!channel)return Promise.resolve(null)
  return new Promise(resolve=>{
   const w={selected,deadline:clock()+timeout,id:null,done:false,timer:null}
   w.finish=value=>{if(w.done)return;w.done=true;cancel(w.timer);if(w.id)waits.delete(w.id);resolve(value)}
   w.timer=delay(()=>w.finish(null),timeout)
   Promise.resolve().then(()=>channel.seal({kind:'manualRecipientCheck',body,selected,dictated:dictated===true})).then(packet=>{
    if(w.done||clock()>=w.deadline){w.finish(null);return}
    w.id=packet.id;waits.set(packet.id,w);return send({...packet,mediaLane:true})
   }).catch(()=>w.finish(null))
  })
 }
 function receive(m){const w=waits.get(m?.reply);if(!w||m.kind!=='manualRecipientResult'||m.selected!==w.selected)return false
  w.finish(clock()<w.deadline&&typeof m.alternate==='string'&&m.alternate!==w.selected?m.alternate:null);return true
 }
 return {check,receive,cancel:()=>{for(const w of waits.values())w.finish(null)}}
}
export function chooseRecipient({container,selected,alternate,clock=Date.now,delay=setTimeout,cancel=clearTimeout,document=globalThis.document,onLayout=()=>{},duration=10000}){
 let done=false,timer=null
 const prompt=document.createElement('div');prompt.className='manualRecipientPrompt';prompt.setAttribute('role','group');prompt.setAttribute('aria-label','Confirm message recipient')
 const heading=document.createElement('div');heading.className='manualRecipientHeading';heading.textContent='Did you mean '+alternate.name+'?'
 const buttons=document.createElement('div');buttons.className='manualRecipientButtons'
 const left=document.createElement('button');left.type='button';left.textContent='Send to '+alternate.name
 const right=document.createElement('button');right.type='button';right.className='manualRecipientDefault';right.textContent='Send to '+selected.name
 const countdown=document.createElement('small');countdown.className='manualRecipientCountdown';countdown.textContent='10s';right.append(countdown)
 buttons.append(left,right);prompt.append(heading,buttons);const target=()=>typeof container==='function'?container():container;const place=()=>{const parent=target();if(prompt.parentNode!==parent){parent.prepend(prompt);onLayout()}};place();const deadline=clock()+duration
 return new Promise(resolve=>{
  const finish=row=>{if(done)return;done=true;cancel(timer);document.removeEventListener('visibilitychange',tick);prompt.remove();onLayout();resolve(row)}
  const tick=()=>{if(done)return;cancel(timer);place();const remain=deadline-clock();if(remain<=0){finish(selected);return}countdown.textContent=Math.ceil(remain/1000)+'s';timer=delay(tick,Math.min(remainingTick(remain),remain))}
  left.onclick=()=>finish(clock()<deadline?alternate:selected);right.onclick=()=>finish(selected)
  document.addEventListener('visibilitychange',tick);tick()
 })
}
const remainingTick=remain=>Math.max(1,remain%1000||1000)
