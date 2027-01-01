// Check the assembled browser shells with no live scripts, accounts or remote reads.
import assert from 'node:assert/strict'
import {readFile,mkdir} from 'node:fs/promises'
import {resolve,join,sep} from 'node:path'
import {pathToFileURL} from 'node:url'
const site=resolve(process.argv[2],'turtle-hares','messages','site')
const web=join(site,'public')
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE?pathToFileURL(process.env.PLAYWRIGHT_MODULE):'playwright-core')
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,headless:true})
const out=process.env.SCREENSHOTS
if(out)await mkdir(out,{recursive:true})
try{
 for(const phone of [true,false])for(const surface of ['housebot','housebot harness']){
  const home=surface==='housebot',id=home?'home':'harness'
  let reference
  for(const reducedMotion of ['reduce','no-preference']){
   const p=await browser.newPage({viewport:phone?{width:393,height:793}:{width:1440,height:960},
    deviceScaleFactor:phone?3:1,isMobile:phone,hasTouch:phone,reducedMotion})
   await p.route('**/*',async r=>{
    const url=new URL(r.request().url())
    if(url.origin!=='https://home.test'||r.request().resourceType()==='script')return r.abort()
    const name=url.pathname==='/'?join(site,'shell.html'):url.pathname==='/housebot/'?
       join(web,'housebot','index.html'):resolve(web,'.'+url.pathname)
    if(name!==join(site,'shell.html')&&!name.startsWith(web+sep))return r.abort()
    return r.fulfill({path:name}).catch(()=>r.abort())
   })
   await p.goto('https://home.test'+(home?'/housebot/':'/'))
   if(!home){
    const opening=await p.locator('#starting').evaluate(el=>{
     const s=getComputedStyle(el)
     return [s.backgroundColor,s.color]
    })
    assert.deepEqual(opening,['rgb(0, 0, 0)','rgb(245, 245, 245)'])
   }
   await p.evaluate(()=>{
    // Reproduce the same DOM transition after the client has finished starting.
    const starting=document.querySelector('#starting')
    if(starting)starting.hidden=true
    document.querySelector('#gate').hidden=false
   })
   const info=await p.evaluate(async()=>{
    await document.fonts.ready
    const label=document.querySelector('.housebot-header .brand span')
    const style=getComputedStyle(label)
    const rect=label.getBoundingClientRect()
    return {name:label.textContent,weight:style.fontWeight,font:style.fontFamily,style:style.fontStyle,
     bottom:getComputedStyle(document.querySelector('.housebot-header')).borderBottomWidth,
     foreground:style.color,brandBg:getComputedStyle(label.parentElement).backgroundColor,
     visible:rect.width>0&&rect.left>0&&rect.right<=innerWidth&&
        document.elementFromPoint(rect.left+rect.width/2,rect.top+rect.height/2)?.closest('.brand')===label.parentElement,
     background:getComputedStyle(document.body).backgroundColor,
     overflow:document.documentElement.scrollWidth>innerWidth,
     fontLoaded:document.fonts.check('720 20px "Noto Sans Mono"')}
   })
   if(out)await p.screenshot({path:join(out,'staged-'+id+'-'+(phone?'phone':'desktop')+'-'+reducedMotion+'.png'),scale:'css'})
   assert.equal(info.name,surface)
   assert.equal(info.style,'normal')
   assert.equal(info.weight,'720')
   assert.match(info.font,/Noto Sans Mono/)
   assert.equal(info.background,'rgb(0, 0, 0)')
   assert.equal(info.bottom,'1px')
   assert.equal(info.foreground,'rgb(245, 245, 245)')
   assert.equal(info.brandBg,'rgba(0, 0, 0, 0)')
   assert.ok(info.visible&&info.fontLoaded&&!info.overflow,JSON.stringify(info))
   if(reference)assert.deepEqual(reference,info)
   reference=info
   await p.close()
  }
  console.log('PASS assembled',surface,phone?'393 × 793 @3x':'1440 × 960','both motion settings')
 }
}finally{await browser.close()}
