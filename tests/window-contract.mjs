// Validate the deployed layout modules in isolated Chromium, including the
// standalone safe-area selector that overrides ordinary layout rules.
import {resolve,join,sep} from 'node:path'
import {pathToFileURL} from 'node:url'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const site=resolve(process.argv[2])
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE))
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,headless:true})
try{
 for(const mobile of [true,false])for(const isHome of [true,false]){
 const p=await browser.newPage({viewport:mobile?{width:393,height:793}:{width:1440,height:960},isMobile:mobile,deviceScaleFactor:mobile?3:1,hasTouch:mobile})
 const cdp=await p.context().newCDPSession(p)
 const insets=mobile?[34,0]:[0]
 const problems=[]
 p.on('pageerror',e=>problems.push(e.name))
 await p.route('**/*',r=>{
   const u=new URL(r.request().url())
   if(u.origin!=='https://test.invalid')return r.abort()
   const name=u.pathname==='/'?'shell.html':u.pathname==='/housebot/'?'public/housebot/index.html':'public'+u.pathname
   const file=resolve(site,name)
   if(!file.startsWith(site+sep))return r.abort()
   if(r.request().resourceType()==='script'&&name!=='public/housebot-layout.mjs')return r.fulfill({body:'',contentType:'text/javascript'})
   return r.fulfill({path:file,contentType:file.endsWith('.mjs')?'text/javascript':undefined}).catch(()=>r.abort())
 })
 await p.goto('https://test.invalid'+(isHome?'/housebot/':'/'))
 await p.evaluate(async home=>{
  const ui=await import('/housebot-layout.mjs')
  document.querySelector('#gate').hidden=true
  document.querySelector(home?'#views':'#thread').hidden=false
  if(!home){document.querySelector('#starting').hidden=true;ui.composeWorkspace()}
  document.documentElement.dataset.hbStandalonePhone='true'
  const nav=document.querySelector(home?'#views>nav':'#tabs')
  await document.fonts.ready
  const b=[...nav.children].filter(el=>!el.hidden)
  const counts={},elements=new Map()
  let current=null
  const controller=ui.retainedTabs({current:()=>current,enter:id=>{
   if(current)elements.get(current).hidden=true
   current=id
   if(!elements.has(id)){
    const el=document.createElement('div')
    el.style.cssText='position:fixed;top:0;left:0;width:100px;height:100px;overflow:auto'
    const content=document.createElement('div')
    content.style.height=id===b[1].idKey?'40px':'1000px';el.append(content)
    document.body.append(el);elements.set(id,el)
   }
   elements.get(id).hidden=false
  },scroll:id=>elements.get(id),refresh:id=>{counts[id]=(counts[id]||0)+1}})
  for(const el of b){
   el.idKey=home?el.dataset.view:el.id
   el.onclick=()=>{
     for(const item of b)item.setAttribute(home?'aria-current':'aria-pressed',el===item?(home?'page':'true'):'false')
     if(home)document.querySelector('#shell').dataset.currentView=el.idKey
     return controller.tap(el.idKey)
   }
  }
  window.navState={b,counts,elements,nav}
 },isHome)
 const nav=isHome?'#views>nav':'#tabs'
 for(const bottom of insets){
  await cdp.send('Emulation.setSafeAreaInsetsOverride',{insets:{bottom,top:mobile?59:0,left:0,right:0}})
  const measured=await p.evaluate(async home=>{
   const {b,nav}=window.navState
   const rows=[]
   for(const tab of b){
     await tab.onclick()
     await new Promise(resolve=>requestAnimationFrame(resolve))
     const box=nav.getBoundingClientRect(),r=b.map(t=>t.getBoundingClientRect())
     rows.push({w:r.map(t=>t.width),x:r.map(t=>t.x),h:box.height,top:r[0].top-box.top,bottom:box.bottom-r[0].bottom,safe:innerHeight-box.bottom,radius:getComputedStyle(nav).borderRadius})
   }
   return rows
  },isHome)
  const first=measured[0]
  assert.ok(first.w.length>1&&first.w.every(w=>w===first.w[0]&&w>0))
  for(const row of measured)assert.deepEqual(row,first)
  assert.equal(first.top,4);assert.equal(first.bottom,4);assert.equal(first.h,54)
  assert.equal(first.radius,'6px')
  assert.equal(first.safe,Math.max(4,bottom))
  console.log('PASS',nav,mobile?'phone':'desktop',first.w.length,'tabs',first.w[0],'px. Exterior',first.safe,'px. Padding',first.top,first.bottom)
 }
 // Real scroll boxes with distinct preserved positions. Only the active tab can refresh.
 await p.evaluate(async()=>{
  const {b,elements}=window.navState
  await b[0].onclick();await new Promise(r=>requestAnimationFrame(r))
  const original=elements.get(b[0].idKey);original.scrollTop=333;original.dataset.kept='yes'
  await b[1].onclick();await b[1].onclick()
  await b[0].onclick();await new Promise(r=>requestAnimationFrame(r))
  if(elements.get(b[0].idKey)!==original||original.scrollTop!==333)throw Error('Position or mount lost')
  await b[0].onclick()
 })
 await p.waitForFunction(()=>{const {elements,b}=window.navState;return elements.get(b[0].idKey).scrollTop===0})
 const result=await p.evaluate(async()=>{
  const {b,counts}=window.navState;const once=counts[b[0].idKey]||0
  await b[0].onclick()
  return [once,counts[b[0].idKey],counts[b[1].idKey]]
 })
 assert.deepEqual(result,[0,1,1]);assert.deepEqual(problems,[])
 await p.close()
 }
}finally{await browser.close()}
