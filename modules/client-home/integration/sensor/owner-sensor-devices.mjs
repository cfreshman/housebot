// The same deployed owner Devices inventory and control lifecycle on a fresh portable owner UI.
import {mountSensorAppControls} from './owner-sensor-app-settings.mjs'
export function mountSensorDevices(root,{request,active=()=>true}){
 const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n}
 const deviceSection=node('section',null,'owner-settings-tools');root.prepend(deviceSection)
 const attached=node('div');deviceSection.append(attached)
 let reading=false,disposed=false,signature=''
 const refreshNames=async()=>{
  if(reading||disposed||document.hidden||!active())return
  reading=true
  try{
   const {hosts}=await request('sensor.names.inventory',{})
   if(disposed||!Array.isArray(hosts)||JSON.stringify(hosts)===signature)return
   signature=JSON.stringify(hosts)
   const next=document.createDocumentFragment()
   for(const h of hosts){
    const entry=node('details'),heading=node('summary',h.label)
    heading.className='device-summary'
    entry.className='device-entry'
    entry.dataset.host=h.id
    entry.open=!![...attached.children].find(o=>o.dataset.host===h.id&&o.open)
    entry.append(heading)
    mountSensorAppControls(entry,h,{request,onChange:()=>{signature='';void refreshNames()}})
    for(const item of h.endpoints){
     const kind=item.kind[0].toUpperCase()+item.kind.slice(1)
     const row=node('div',kind+' · '+(item.label||item.id.slice(-5)))
     row.style.cssText='font-size:13px;color:#ccc;margin:4px 0 10px 16px;overflow-wrap:anywhere'
     entry.append(row)
    }
    next.append(entry)
   }
   attached.replaceChildren(next)
  }catch{}finally{reading=false}
 }
 const namesTimer=setInterval(refreshNames,7000)
 void refreshNames()
 return {close(){disposed=true;clearInterval(namesTimer)}}
}
