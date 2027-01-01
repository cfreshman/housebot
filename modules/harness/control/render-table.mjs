// Read-only rendering for the paired Table component. The fixture has no device keys,
// no relay access, no session storage and no message delivery callbacks.
import {readFileSync as read, existsSync, mkdirSync,writeFileSync as write} from 'node:fs'
import {join,resolve,dirname} from 'node:path'
import {createRequire} from 'node:module'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {tableSnapshot,occupiedBounds,tableIdentifier} from '../messages/site/public/table-data.mjs'
const repo=resolve(dirname(fileURLToPath(import.meta.url)),'..')
export async function loadTable(id){
 tableIdentifier(id)
 const {loadDesk}=await import('../messages/credentials.mjs')
 const {link}=await import('../messages/link.mjs')
 const {machine}=await import('../config/machines.mjs')
 const {boardKey}=await import('../messages/public/board-data.mjs')
 const {readTable}=await import('../messages/site/public/table-wire.mjs')
 const desktop=await loadDesk(join(process.env.LOCALAPPDATA,'OrbitLocal'))
 if(!desktop)throw Error('No local Table identity')
 const send=link(machine.hubOrigin)
 return readTable(await boardKey(desktop.token),(op,args)=>send(op,args,desktop.token),id)
}
export function collisions(items){
 return items.flatMap((a,i)=>items.slice(i+1).filter(b=>a.x<b.x+b.width&&b.x<a.x+a.width&&a.y<b.y+b.height&&b.y<a.y+a.height).map(b=>[a.title,b.title]))
}
export async function renderTable({input,table,out,assets,groups=false,clip,open,inspect,images,portrait=true}){
 if(!out||!!input===!!table)throw Error('Choose --table ID or --input snapshot.json and specify --out DIR')
 const value=input?(typeof input==='string'?JSON.parse(read(input,'utf8')):input):await loadTable(table)
 const data=tableSnapshot(value)
 data.items=data.items.filter(x=>!x.archived&&x.table===data.id)
 if(!data.items.length)throw Error('No visible Table items')
 const media=images?JSON.parse(read(images,'utf8')):{}
 const folder=resolve(out)
 mkdirSync(folder,{recursive:true})
 const dir=assets?resolve(assets):join(repo,'messages/site/public')
 const shell=read(assets?join(dir,'shell.html'):join(repo,'messages/site/shell.html'),'utf8')
 const files=['app.css','board.css','finish.css','table-pane.css','table-compose.css','table-data.mjs','table-pane.mjs','deployment-profile.mjs','icons.svg','noto-sans-mono.ttf','table-atlas.mjs','table-atlas.css']
 const sources=new Map()
 for(const f of files){const p=join(dir,f);if(existsSync(p))sources.set('/'+f,read(p))}
 const pw=join(repo,'work/pwa-browser-check')
 process.env.PLAYWRIGHT_BROWSERS_PATH=join(pw,'browsers')
 const {webkit}=createRequire(join(pw,'package.json'))('playwright-core')
 const browser=await webkit.launch({headless:true})
 try{
  const page=await browser.newPage({viewport:{width:393,height:793},deviceScaleFactor:3,isMobile:true,hasTouch:true,serviceWorkers:'block',locale:'en-US',timezoneId:'America/New_York'})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  const blank=shell.replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace(/<iframe\b[^>]*>[\s\S]*?<\/iframe>/gi,'')
  await page.route('**/*',route=>{
   const u=new URL(route.request().url())
   if(u.origin!=='https://table.invalid')return route.abort()
   if(u.pathname==='/')return route.fulfill({body:blank,contentType:'text/html;charset=utf-8'})
   if(!sources.has(u.pathname))return route.abort()
   return route.fulfill({body:sources.get(u.pathname),contentType:({mjs:'text/javascript',css:'text/css',svg:'image/svg+xml',ttf:'font/ttf'})[u.pathname.split('.').pop()]})
  })
  await page.goto('https://table.invalid/')
  await page.evaluate(async ({data,media})=>{
   const $=id=>document.getElementById(id)
   const {createTablePane}=await import('/table-pane.mjs')
   for(const id of ['starting','connect','workAdd','workFilters','scopeClear','workSummary'])if($(id))$(id).hidden=true
   for(const n of $('shell').children)if(n.id!=='thread')n.hidden=true
   $('shell').style.setProperty('--footSafe','34px','important')
   $('thread').hidden=false;$('thread').setAttribute('data-board','')
   $('workspace').hidden=false;$('workBody').className='tableHost'
   for(const id of ['tasksTab','tablesTab'])if($(id))$(id).setAttribute('aria-pressed','true')
   if($('all'))$('all').setAttribute('aria-pressed','false')
   for(const node of document.querySelectorAll('#tabs button'))node.setAttribute('aria-pressed',String(node.id==='tasksTab'))
   const host=$('workBody')
   window.snapshot=data
   window.mount=async camera=>{
    window.pane?.dispose();host.replaceChildren()
    window.pane=createTablePane({host,readSnapshot:async()=>data,loadCamera:()=>camera,saveCamera:(_,c)=>{window.camera=c},
      resolveImage:async n=>Object.hasOwn(media,n.asset)?media[n.asset]:null,onAttach:async r=>{window.attachment=r.kind},onOpenTable:id=>{window.opened=id},
      onBackToDirectory:data.id==='table'?null:()=>{window.directory=true}})
    await pane.refresh()
    await document.fonts.ready
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
   }
   await window.mount()
  },{data,media})
  const viewport=page.locator('.tableViewport')
  const rect=await viewport.boundingBox()
  if(!rect||!await page.locator('.tableObject').count())throw Error('Viewer did not render the snapshot. '+errors.join(' '))
  const snap=async (name)=>{await page.waitForTimeout(80);await page.screenshot({path:join(folder,name+'.png'),scale:'css',animations:'disabled'})}
  if(portrait)await snap('home')
  const result={id:data.id,name:data.metadata.name,count:data.items.length,viewport:rect,overlaps:collisions(data.items),missingImages:data.items.filter(t=>t.kind==='image'&&!media[t.asset]).map(t=>t.id),errors}
  result.overflow=await page.evaluate(()=>Array.from(document.querySelectorAll('.tableObject')).flatMap(n=>{
   const t=n.querySelector('b')
   return n.scrollWidth>n.clientWidth+1||n.scrollHeight>n.clientHeight+2||t&&(t.scrollHeight>t.clientHeight+2||t.scrollWidth>t.clientWidth+2)?[n.getAttribute('aria-label')]:[]
  }))
  if(inspect)await inspect({page,snap,rect,data,result})
  if(open)await page.evaluate(async id=>{await window.mount();window.pane.openItem(id)},open).then(()=>snap('item'))
  if(groups)for(const [i,g] of data.items.filter(n=>n.kind==='landmark').entries()){
   await page.evaluate(async c=>window.mount(c),{x:g.x+g.width/2,y:g.y+rect.height/(2*.72)-90,scale:.72})
   await snap('section-'+(i+1))
  }
  const b=clip||occupiedBounds(data.items)
  const w=b.x2-b.x1,h=b.y2-b.y1
  if(!(w>0&&h>0))throw Error('Invalid clip')
  const s=Math.min(1,1600/(w+140),1800/(h+140))
  // Full-board contact sheet. Keep the phone media queries and real card styling.
  await page.evaluate(async ({b,s,w,h})=>{
   await window.mount({x:0,y:0,scale:.72})
   const v=document.querySelector('.tableViewport').cloneNode(true),world=v.querySelector('.tableWorld')
   for(const n of [...v.children])if(n!==world)n.remove()
   const parent=document.querySelector('.workTable').cloneNode(false)
   parent.className=document.querySelector('.workTable').className
   parent.style.cssText=document.querySelector('.workTable').style.cssText
   document.body.replaceChildren(parent);parent.append(v)
   const width=Math.ceil((w+140)*s),height=Math.ceil((h+140)*s)
   document.documentElement.style.cssText='overflow:visible;width:'+width+'px;height:'+height+'px'
   document.body.style.cssText='overflow:visible;width:'+width+'px;height:'+height+'px'
   parent.style.width=width+'px';parent.style.height=height+'px'
   v.style.minHeight='0';v.style.backgroundSize=(18*s)+'px '+(18*s)+'px';v.style.backgroundPosition='0 0'
   world.style.clipPath='none'
   v.classList.remove('mapOverview')
   world.style.transform='translate('+((70-b.x1)*s)+'px,'+((70-b.y1)*s)+'px) scale('+s+')'
   await document.fonts.ready
  },{b,s,w,h})
  await page.screenshot({path:join(folder,clip?'clip.png':'overview.png'),scale:'css',animations:'disabled',fullPage:true})
  write(join(folder,'audit.json'),JSON.stringify(result,null,2))
  return result
 }finally{await browser.close()}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 const flags=process.argv.slice(2),value=k=>flags.includes(k)?flags[flags.indexOf(k)+1]:undefined
 const nums=value('--clip')?.split(',').map(Number)
 if(nums&&(nums.length!==4||!nums.every(Number.isFinite)))throw Error('Use --clip x1,y1,x2,y2')
 const r=await renderTable({table:value('--table'),input:value('--input'),out:value('--out'),assets:value('--assets'),images:value('--images'),groups:flags.includes('--groups'),open:value('--item'),clip:nums&&{x1:nums[0],y1:nums[1],x2:nums[2],y2:nums[3]}})
 console.log(JSON.stringify({name:r.name,items:r.count,overlaps:r.overlaps.length,overflow:r.overflow.length,missingImages:r.missingImages.length,errors:r.errors}))
}
