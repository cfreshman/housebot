import {lockup} from './brand.mjs'
const paths={
 room:'M12 2 2 7.4 12 13l10-5.6L12 2ZM2 7.4V17l10 5 10-5V7.4M12 13v9',
 camera:'M3 6h12v12H3zM15 10l6-4v12l-6-4z',mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 1 1-6 0zM5 10v2a7 7 0 0 0 14 0v-2M12 19v3',
 devices:'M4 3h16v12H4zM8 20h8M12 15v5M2 7v11h4',scan:'M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6M3 12h18',
 settings:'M3 6h7m4 0h7M3 12h11m4 0h3M3 18h3m4 0h11M10 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z',
 more:'M4 12h.1M12 12h.1M20 12h.1M3 12a1 1 0 1 0 2 0 1 1 0 1 0-2 0M11 12a1 1 0 1 0 2 0 1 1 0 1 0-2 0M19 12a1 1 0 1 0 2 0 1 1 0 1 0-2 0',
 close:'M5 5l14 14M5 19 19 5',arrow:'m9 5 7 7-7 7',back:'m14 5-7 7 7 7',
 plus:'M4 12h16M12 4v16',stats:'M4 19v-6m5 6V4m6 15V9m5 10V6',chat:'M4 4h16v13H9l-5 4zM8 9h8M8 13h4',
 tasks:'M3 6l2 2 4-5M12 6h9M3 12l2 2 4-5M12 12h9M3 18l2 2 4-5M12 18h9',
 agent:'M12 2v4M5 6h14v13H5zM2 10v5M22 10v5M9 11v2M15 11v2M9 16h6',
 knowledge:'M12 4a2 2 0 1 1 0 .1M3 18a2 2 0 1 1 0 .1M17 18a2 2 0 1 1 0 .1M13 6 6 16m9-10 4 10M7 18h10',
 speaker:'M3 8h5l5-4v16l-5-4H3zM17 8q4 4 0 8m3-11q6 7 0 14',check:'M4 12l5 5L20 6',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2',
 location:'M12 22S4 14 4 9a8 8 0 1 1 16 0c0 5-8 13-8 13ZM9 9a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
 layers:'m2 7 10-5 10 5-10 5ZM2 12l10 5 10-5M2 17l10 5 10-5',
 send:'M3 3l19 9-19 9 4-9zM7 12h14',phone:'M6 2h4l1 5-3 2a15 15 0 0 0 7 7l2-3 5 1v4q0 5-6 3Q5 17 3 8q-1-5 3-6z',
 rotate:'M4 9a9 9 0 1 1 1 8M4 3v6h6',
}
export const esc=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]))
export const icon=name=>`<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[name]||paths.devices}"/></svg>`
export const btn=(action,label,symbol='',cls='')=>`<button type="button" class="button ${cls}" data-do="${esc(action)}">${symbol?icon(symbol):''}${esc(label)}</button>`
export const ib=(action,label,symbol)=>`<button type="button" class="iconButton" data-do="${esc(action)}" aria-label="${esc(label)}">${icon(symbol)}</button>`
export const badge=(s,cls='')=>`<span class="badge ${cls}">${esc(s)}</span>`
export const row=(action,symbol,title,desc='',end=icon('arrow'),mode='')=>`<button class="row" data-do="${esc(action)}"${mode?' data-optic="'+esc(mode)+'"':''}><span class="glyph" data-kind="${esc(symbol)}">${icon(symbol)}</span><span class="copy"><strong>${esc(title)}</strong>${desc?`<small>${esc(desc)}</small>`:''}</span>${end}</button>`
export const field=(name,label,value='',required=false)=>`<label>${esc(label)}<input name="${name}" value="${esc(value)}" ${required?'required':''}></label>`
export const select=(name,label,options,selected)=>`<label>${label}<select name="${name}">${options.map(x=>`<option ${x===selected?'selected':''}>${esc(x)}</option>`).join('')}</select></label>`
export const submit=text=>`<button class="button primary" type="submit">${esc(text)}</button>`
export const tabs=(labels,active,prefix)=>`<div class="tabs">${labels.map(x=>`<button data-do="${prefix}:${esc(x)}" aria-pressed="${x===active}">${esc(x)}</button>`).join('')}</div>`
export const spectrum=(n=46)=>`<div class="spectrum" aria-hidden="true">${Array.from({length:n},(_,i)=>`<i style="height:${16+Math.abs(Math.sin(i*.26)*Math.cos(i*1.67))*80}%;animation-delay:-${i*.19}s"></i>`).join('')}</div>`
let toastTimer
export function toast(message){
 const t=document.querySelector('#toast');t.textContent=message;t.hidden=false
 clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.hidden=true,3000)
}
export function modal(title,html,save) {
 const d=document.querySelector('dialog')
 if(d.open)d.close()
 const abort=new AbortController()
 d.innerHTML=`<header class="spread"><h2 id="modalTitle">${esc(title)}</h2>${ib('close','Close','close')}</header>
 <div class="body">${save?`<form>${html}</form>`:html}</div><p role="alert"></p>`
 d.onclose=()=>{if(!d.open)abort.abort()}
 if(save)d.querySelector('form').onsubmit=async e=>{
   e.preventDefault()
   const f=e.currentTarget,b=f.querySelector('[type=submit]')
   b.disabled=true
   try {await save(Object.fromEntries(new FormData(f)),f);if(d.contains(f))d.close()}
   catch(error){d.querySelector('[role=alert]').textContent=error.message}
   finally{b.disabled=false}
 }
 d.showModal()
 return {body:d.querySelector('.body'),dialog:d,signal:abort.signal}
}
export function shell({harness,nav,label,other}){
 document.body.dataset.app=harness?'harness':'home'
 document.body.innerHTML=`<header class="bar">${lockup(harness?'harness':'housebot')}
 <div class="actions"><span class="stamp" data-state="${label==="Paired"?"paired":"preview"}">${esc(label)}</span>${ib('pair','Pair device','scan')}</div></header>
 <div class="layout"><aside><div class="label">${harness?'Workspace':'Home'}</div><nav>${nav.map(([key,text,sym])=>`<button data-do="go:${key}">${icon(sym)}${text}</button>`).join('')}</nav>
 <div class="foot"><span class="label">${label==="Preview"?"Local preview":"Local home"}</span>${other?`<a class="line" href="${other}">${icon('layers')}${harness?'housebot':'housebot harness'}</a>`:''}</div></aside><main></main></div>
 <dialog aria-labelledby="modalTitle"></dialog><div id="toast" role="status" hidden></div>`
}
