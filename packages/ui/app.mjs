import {shell,esc,btn,ib,icon,row,field,modal,submit,toast} from './components.mjs'
import {deviceRows,editDevice,pair} from './devices.mjs'
import {locator} from '../enrollment/scanner.mjs'
import {request,session} from '../enrollment/http.mjs'

export async function boot(app){
 const {harness,nav,connect,render,action}=app
 const info=await session(harness)
 if(!info)return
 const rpc=(op,input)=>request(op,input,harness)
 const origin=location.origin, client=connect(rpc,origin)
 const preview=info.preview?{harness:info.harness,start:type=>rpc('preview.start',{type}),finish:id=>rpc('preview.finish',{id})}:null
 const other=info.harness?(harness?'/housebot/':'/harness/'):null
 const initial=locator(location.href,origin)?location.href:null
 let start=nav[0][0]
 const current=()=>location.hash.slice(1)||start
 const go=key=>{document.querySelector('dialog')?.close();if(current()===key)refresh();else location.hash=key}
 shell({harness,nav,label:preview?'Preview':'Paired',other})
 const main=document.querySelector('main')
 const ctx={client,rpc,preview,origin,other,refresh,go,devices:[],main,info,
   read:(view,input={})=>rpc('provider.read',{view,input})}
 if(app.initialize)start=await app.initialize(ctx)||start
 let generation=0,dispose
 const stop=()=>{dispose?.();dispose=null}
 window.addEventListener('pagehide',stop)
 window.addEventListener('pageshow',e=>{if(e.persisted)refresh().catch(error)})
 async function refresh(){
   stop()
   const seq=++generation
   const key=current(), section=nav.find(n=>n[0]===key)||nav.at(-1)
   main.setAttribute('aria-busy','true')
   if(!main.querySelector('h1')||main.dataset.page!==key)main.innerHTML='<p role="status">Loading '+esc(section[1].toLowerCase())+'…</p>'
   main.dataset.page=key
   const devices=await client.list()
   if(seq!==generation)return
   Object.assign(ctx,{key,devices})
   document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-current',b.dataset.do==='go:'+section[0]?'page':'false'))
   let body
   try{
   body=key==='devices'?{title:'Devices',eyebrow:devices.length+' paired',tools:btn('pair','Pair device','scan','primary'),
    html:deviceRows(devices)}:key==='more'?{title:'More',eyebrow:app.name,html:(typeof app.more==='function'?app.more(ctx):app.more).map(([k,l,i,d])=>row('go:'+k,i,l,d)).join('')+
    (other?row('other','layers',harness?'housebot':'housebot harness','Open the other app'):'')}:await render(ctx)
   }catch{
     body={title:section[1],eyebrow:'Provider unavailable',html:'<p>Could not load a fresh response. The home connection may be offline.</p>'+btn('reload','Retry','rotate')}
   }
   if(seq!==generation)return
   main.innerHTML=`<div class="enter"><div class="title"><div><div class="label">${esc(body.eyebrow)}</div><h1>${esc(body.title)}</h1></div>${body.tools||''}</div>${body.html}</div>`
   main.setAttribute('aria-busy','false')
   document.title=body.title+' · '+app.name
   dispose=body.mount?.(main)
 }
 const error=e=>toast(e.message||'Unavailable')
 async function act(b){
   const [op,...args]=b.dataset.do.split(':')
   if(op==='go')return go(args[0])
   if(op==='reload'){ctx.members=null;return refresh()}
   if(op==='other')return location.assign(other)
   if(op==='close')return document.querySelector('dialog').close()
   if(op==='pair')return pair(ctx)
   if(op==='device')return editDevice(ctx.devices.find(x=>x.id===args[0]),ctx)
   return action(op,args,ctx,b)
 }
 document.addEventListener('click',e=>{const b=e.target.closest('[data-do]');if(b)act(b).catch(error)})
 window.addEventListener('hashchange',()=>{scrollTo(0,0);document.querySelector('dialog').close();refresh().catch(error)})
 if(initial)history.replaceState(null,'',location.pathname)
 await refresh()
 if(initial)await pair({...ctx,raw:initial})
}
