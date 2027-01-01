import {esc,btn,modal,toast,submit} from '../../packages/ui/components.mjs'
export const uid=()=>crypto.randomUUID()
export const date=n=>n?new Date(n).toLocaleString():'—'
export const rowTime=n=>new Date(n).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'})
export const area=(name,title,value='',needed=false)=>`<label>${esc(title)}<textarea name="${name}" ${needed?'required':''}>${esc(value)}</textarea></label>`
export const choose=(name,title,items,value)=>`<label>${esc(title)}<select name="${name}">${items.map(([k,t])=>`<option value="${esc(k)}" ${k===value?'selected':''}>${esc(t)}</option>`).join('')}</select></label>`
export const check=(name,title,v)=>`<label class="line"><input type="checkbox" name="${name}" ${v?'checked':''}>${esc(title)}</label>`
export const item=(name,title,type,value,attrs='')=>`<label>${title}<input name="${name}" type="${type}" value="${esc(value)}" ${attrs}></label>`
export const section=(text,html,tools='')=>`<section class="section"><div class="spread"><h2>${esc(text)}</h2>${tools}</div>${html}</section>`
export const empty=s=>`<p class="blank">${esc(s)}</p>`
export const count=(n,title)=>n+' '+title+(n===1?'':'s')
export async function finish(ctx,text){document.querySelector('dialog').close();await ctx.refresh();toast(text)}
export function confirmChange(title,details,label,apply){
 modal(title,`<p>${esc(details)}</p><div class="actions">${btn('close','Keep')}${submit(label)}</div>`,apply)
}
export const people=[{key:'scout',name:'Scout',role:'Observation review',status:'Ready',host:'Sample home'},
 {key:'relay',name:'Relay',role:'Home coordinator',status:'Working',busy:true,host:'Sample home'},
 {key:'atlas',name:'Atlas',role:'Mapping',status:'Offline',available:false,host:'Sample home'}]
export async function members(ctx){
 if(ctx.members)return ctx.members
 ctx.rosterOffline=false
 try{
  ctx.members=ctx.preview?people:ctx.info.providers?.agents?await ctx.read('agents'):[]
 }catch{ctx.rosterOffline=true;ctx.members=[]}
 return ctx.members
}
export function picker(ctx,selected,local='Personal notes'){
 const all=[['local',local],...(ctx.members||[]).map(a=>[a.key,a.name+(a.host?' · '+a.host:'')])]
 if(selected&&!all.some(([k])=>k===selected))all.push([selected,selected+' · unavailable'])
 return all
}
export function error(e){toast(e.message||'Could not complete this change.')}
