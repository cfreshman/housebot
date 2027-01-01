// CSS-only layout test of the real static shells. No account, clicks, grants or data.
import assert from 'node:assert/strict'
import {resolve,join,sep} from 'node:path'
import {pathToFileURL} from 'node:url'
const site=resolve(process.argv[2])
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE?pathToFileURL(process.env.PLAYWRIGHT_MODULE):'playwright-core')
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,headless:true})
try{
 for(const mobile of [true,false])for(const home of [true,false]){
  const p=await browser.newPage({viewport:mobile?{width:393,height:793}:{width:1440,height:960},deviceScaleFactor:mobile?3:1,hasTouch:mobile,isMobile:mobile})
  await p.route('**/*',async route=>{
    const u=new URL(route.request().url())
    if(u.origin!=='https://test.invalid'||route.request().resourceType()==='script')return route.abort()
    const file=u.pathname==='/'?join(site,'shell.html'):u.pathname==='/housebot/'?join(site,'public/housebot/index.html'):resolve(site,'public','.'+u.pathname)
    if(!file.startsWith(site+sep))return route.abort()
    await route.fulfill({path:file}).catch(()=>route.abort())
  })
  await p.goto('https://test.invalid'+(home?'/housebot/':'/'))
  const result=await p.evaluate(async home=>{
    document.querySelector('#gate').hidden=true
    if(!home)document.querySelector('#starting').hidden=true
    document.querySelector(home?'#views':'#thread').hidden=false
    const nav=document.querySelector(home?'#views > nav':'#tabs')
    const tabs=Array.from(nav.children).filter(el=>!el.hidden)
    await document.fonts.ready
    const sizes=[]
    for(const tab of tabs){
     if(home)document.querySelector('#shell').dataset.currentView=tab.dataset.view
     for(const elem of tabs)elem.setAttribute(home?'aria-current':'aria-pressed',elem===tab?(home?'page':'true'):'false')
     const rects=tabs.map(el=>{const r=el.getBoundingClientRect();return [r.width,r.height,r.x+r.width/2]})
     sizes.push(rects)
    }
    const rgb=getComputedStyle(document.body).backgroundColor
    return {sizes,rgb,root:getComputedStyle(document.documentElement).backgroundColor,
      equal:sizes.every(row=>row.every(r=>r[0]===row[0][0]&&r[1]===row[0][1]&&r[0]>0)),
      center:sizes.every(row=>JSON.stringify(row)===JSON.stringify(sizes[0]))}
  },home)
  assert.equal(result.rgb,result.root)
  assert.ok(result.center&&result.equal,JSON.stringify(result.sizes[0]))
  console.log(mobile?'phone':'desktop',home?'housebot':'harness',result.sizes.length,'equal widths',result.sizes[0][0][0],result.rgb)
  await p.close()
 }
}finally{await browser.close()}
