import {sourceKey} from './portable-camera.mjs'
const slot='hb-console-source-keys'
const plural={microphone:'Microphone',camera:'Camera',speaker:'Speaker',display:'Display'}
const kinds={audioinput:'microphone',videoinput:'camera',audiooutput:'speaker'}
const html=(tag,txt,cls)=>{const e=document.createElement(tag);if(txt!==undefined)e.textContent=txt;if(cls)e.className=cls;return e}
const keys=()=>{try{return JSON.parse(localStorage.getItem(slot)||'{}')}catch{return {}}}
// Use the producer's salted input identity. Hardware identifiers and the
// browser's raw device descriptions remain in this browser.
export async function attached(){
 const devices=await navigator.mediaDevices?.enumerateDevices?.().catch(()=>[])||[]
 let table=keys()
 const result=[{kind:'display',key:'display-main',hint:'This screen'}]
 const seen=new Set()
 for(const d of devices){
  const kind=kinds[d.kind],id=d.deviceId
  if(!kind||!id||seen.has(kind+':'+id))continue
  if((id==='communications'||id==='default')&&d.groupId&&devices.some(x=>x.kind===d.kind&&x.groupId===d.groupId&&x.deviceId&&x.deviceId!==id&&!['default','communications'].includes(x.deviceId)))continue
  seen.add(kind+':'+id)
  let key
  if(kind==='speaker'){
   const index='speaker:'+id
   key=table[index]??='speaker-'+crypto.randomUUID().replaceAll('-','').slice(0,18)
  }else{
   const allocated=sourceKey(kind,id,table)
   table=allocated.keys;key=allocated.key
  }
  result.push({kind,key,hint:d.label||plural[kind]+' '+(1+result.filter(x=>x.kind===kind).length)})
 }
 try{localStorage.setItem(slot,JSON.stringify(table))}catch{}
 return result
}
export function mountNames(root,request){
 const section=html('section',undefined,'panel device-names'),head=html('div',undefined,'names-head'),list=html('div'),status=html('p','Loading device names…','names-status'),refresh=html('button','Refresh')
 refresh.type='button';status.setAttribute('role','status')
 head.append(html('h2','Device & connections'),refresh);section.append(head,list,status);root.prepend(section)
 let stopped=false,busy=false,pending=false,timer=null,signature='',lastView,local=[],payload=[]
 const edits=new Map()
 function paint(data){
  const hints=new Map(local.map(r=>[r.key,r.hint]))
  lastView=data
  const host={id:data.id,kind:'host',label:data.label}
  const rows=[host,...data.endpoints].sort((a,b)=>['host','microphone','camera','display','speaker'].indexOf(a.kind)-['host','microphone','camera','display','speaker'].indexOf(b.kind))
  const mark=JSON.stringify([rows,local])
  if(mark===signature)return
  if(list.contains(document.activeElement)||edits.size)return
  signature=mark;list.replaceChildren()
  let group=''
  for(const row of rows){
   const isHost=row.kind==='host',title=isHost?'Device name':plural[row.kind]
   const groupName=isHost?'':(['microphone','camera'].includes(row.kind)?'Inputs':'Outputs')
   if(groupName!==group){list.append(html('h3',groupName));group=groupName}
   const box=html('form',undefined,'name-form'),wrap=html('label'),cap=html('span',title),field=html('input'),button=html('button','Save')
   box.dataset.kind=row.kind;box.dataset.endpoint=row.id
   const hint=isHost?'This sensor':hints.get(row.key)||title+' · '+row.id.slice(-5)
   const extra=html('small',isHost?'':hint,'endpoint-hint')
   if(!isHost&&hint!==title)cap.append(extra)
   field.type='text';field.autocomplete='off';field.spellcheck=false;field.value=row.label||'';field.placeholder=hint
   field.setAttribute('aria-label',isHost?'Device name':title+' name · '+hint)
   button.type='submit';button.disabled=true;button.setAttribute('aria-label','Save '+title.toLowerCase())
   field.oninput=()=>{button.disabled=field.value.trim()===(row.label||'');if(!button.disabled)edits.set(row.id,field.value);else edits.delete(row.id)}
   field.onkeydown=e=>{if(e.key==='Escape'){field.value=row.label||'';field.oninput();field.blur()}}
   box.onsubmit=async e=>{
    e.preventDefault();if(button.disabled||stopped)return
    const value=field.value.trim()
    button.disabled=true;field.readOnly=true;status.textContent='Saving…'
    try{
     const saved=await request('sensor.names.set',{id:row.id,kind:row.kind,label:value,endpoints:payload})
     if(stopped)return
     const got=isHost?saved:saved.endpoints.find(x=>x.id===row.id)
     if(!got||(got.label||'')!==value)throw Error('Unconfirmed')
     row.label=got.label;field.value=value;edits.delete(row.id);lastView=saved
     status.textContent=value?'Saved '+value+'.':'Saved. The default name will be shown.'
     button.textContent='Saved';setTimeout(()=>button.textContent='Save',1400)
    }catch{button.disabled=false;status.textContent='Name wasn’t saved. Check the connection and try again.'}
    finally{field.readOnly=false}
   }
   wrap.append(cap,field);box.append(wrap,button);list.append(box)
  }
 }
 async function update(force=false){
  if(stopped||document.body.dataset.settings!=='on'||document.hidden)return
  if(busy){pending=true;return}
  busy=true
  try{
   local=await attached();if(stopped)return
   payload=local.map(({kind,key})=>({kind,key}))
   const data=await request('sensor.names.read',{endpoints:payload})
   if(stopped)return
   if(force)signature=''
   paint(data)
   if(!status.textContent.startsWith('Saved')||force)status.textContent='Names are shared with Station and the owner app.'
  }catch{if(!stopped)status.textContent='Names unavailable. Refresh to retry.'}
  finally{busy=false;if(pending&&!stopped){pending=false;void update()}}
 }
 const changed=()=>{clearTimeout(timer);timer=setTimeout(()=>void update(),280)}
 const observer=new MutationObserver(changed)
 observer.observe(document.body,{attributes:true,attributeFilter:['data-settings']})
 refresh.onclick=()=>void update(true);navigator.mediaDevices?.addEventListener?.('devicechange',changed);document.addEventListener('visibilitychange',changed)
 const poll=setInterval(()=>{if(!edits.size&&!busy)void update()},12000)
 void update()
 return ()=>{stopped=true;clearInterval(poll);clearTimeout(timer);observer.disconnect();navigator.mediaDevices?.removeEventListener?.('devicechange',changed);document.removeEventListener('visibilitychange',changed);section.remove()}
}
