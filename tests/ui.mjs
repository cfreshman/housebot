import {serve} from '../tools/service.mjs'
import {initialize} from '../tools/bootstrap.mjs'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'
import {mkdtemp,rm,mkdir} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {createServer} from 'node:net'
import assert from 'node:assert/strict'

const {chromium}=await import(process.env.PLAYWRIGHT_MODULE?pathToFileURL(process.env.PLAYWRIGHT_MODULE):'playwright-core')
const output=process.env.SCREENSHOTS
if(output)await mkdir(output,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,headless:true,
 args:['--disable-background-networking','--mute-audio','--use-fake-device-for-media-stream']})
const errors=[]
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
const sizes={mobile:{viewport:{width:393,height:793},deviceScaleFactor:3,isMobile:true,hasTouch:true},desktop:{viewport:{width:1440,height:960},deviceScaleFactor:1}}
const click=async(p,selector)=>{const el=p.locator(selector).first();if(p.viewportSize().width===393)await el.tap();else await el.click()}
const act=(p,op)=>click(p,'[data-do="'+op+'"]')
async function page(server,size='mobile',motion='reduce'){
 const c=await browser.newContext({...sizes[size],reducedMotion:motion})
 await c.route('**/*',r=>new URL(r.request().url()).origin===server.origin?r.continue():r.abort())
 const p=await c.newPage()
 p.setDefaultTimeout(5000)
 p.on('pageerror',e=>{errors.push(e.message);console.error(e.message)})
 return p
}
async function check(p,screen,shot=true) {
 await sleep(480)
 const view=await p.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,
  title:document.title,body:document.body.innerText.slice(0,86),
  motion:document.querySelector('.enter')&&getComputedStyle(document.querySelector('.enter')).animationDuration,
  bad:[...document.querySelectorAll('button,input,select,h1')].filter(x=>x.getBoundingClientRect().right>innerWidth+2).map(x=>x.textContent)}))
 if(shot&&output)await p.screenshot({timeout:30000,path:join(output,screen+'.png'),animations:'allow'})
 assert.equal(view.scroll,view.width,JSON.stringify(view))
 assert.deepEqual(view.bad,[],JSON.stringify(view))
 if(view.motion)assert.equal(view.motion,'0.4s')
 console.log('OK',screen,view.width,view.title)
}
async function ready(p){await p.locator('main h1').first().waitFor()}
const preview=await serve({preview:true,harness:true})
const temp=await mkdtemp(join(tmpdir(),'housebot-ui-'))
let service
try{
 for(const size of ['mobile','desktop']){
  for(const motion of ['reduce','no-preference']){
   const p=await page(preview,size,motion)
   const snap=(name)=>check(p,size+'-'+name,motion==='reduce')
   for(const a of ['housebot','harness']){
    await p.goto(preview.origin+'/'+a+'/');await ready(p);await snap(a)
    const colors=await p.evaluate(()=>{
      const css=s=>getComputedStyle(document.querySelector(s))
      return {background:css('body').backgroundColor,nav:css('nav [aria-current=page]').color,
       primary:css('main .primary').backgroundColor,mark:!!document.querySelector('.brand svg'),
       stamp:getComputedStyle(document.querySelector('.stamp'),'::before').color}
    })
    const action='rgb(9, 141, 235)'
    assert.deepEqual(colors,{background:'rgb(13, 8, 25)',nav:action,primary:action,mark:true,stamp:action})
    const header=await p.evaluate(async()=>{
     await document.fonts.ready
     const label=document.querySelector('.brand span'),style=getComputedStyle(label)
     const mark=document.querySelector('.housebot-mark')
     const img=new Image()
     img.src='/icon-1024.png';await img.decode()
     const canvas=document.createElement('canvas')
     canvas.width=img.width;canvas.height=img.height
     const g=canvas.getContext('2d')
     g.drawImage(img,0,0)
     const rgba=g.getImageData(0,0,1024,1024).data
     let left=1024,top=1024,right=0,bottom=0
     for(let y=0;y<1024;y++)for(let x=0;x<1024;x++){
       const i=4*(y*1024+x)
       if(rgba[i]|rgba[i+1]|rgba[i+2]){
         left=Math.min(left,x);top=Math.min(top,y);right=Math.max(right,x);bottom=Math.max(bottom,y)
       }
     }
     const read=(x,y)=>Array.from(rgba.subarray((x+y*1024)*4,(x+y*1024)*4+3))
     return {name:label.textContent,font:style.fontFamily,weight:style.fontWeight,style:style.fontStyle,
       spacing:parseFloat(style.letterSpacing)/parseFloat(style.fontSize),
       loaded:document.fonts.check('720 22px "Noto Sans Mono"'),
       textStyles:['body','h1','nav button','main button'].map(selector=>{
         const t=getComputedStyle(document.querySelector(selector))
         return [t.fontFamily.includes('Noto Sans Mono'),t.fontStyle]
       }),
       sizes:['body','h1','nav button'].map(selector=>getComputedStyle(document.querySelector(selector)).fontSize),
       headingWeight:getComputedStyle(document.querySelector('h1')).fontWeight,
       clear:mark.getBoundingClientRect().right<=label.getBoundingClientRect().left&&label.getBoundingClientRect().right<document.querySelector('.stamp').getBoundingClientRect().left,
       margins:[left,top,1023-right,1023-bottom],pixels:[read(512,350),read(350,595),read(660,590)]}
    })
    assert.equal(header.name,a==='harness'?'housebot harness':'housebot')
    assert.equal(header.weight,'720');assert.equal(header.style,'normal')
    assert(header.clear&&header.loaded&&header.font.includes('Noto Sans Mono'))
    assert(header.textStyles.every(([noto,style])=>noto&&style==='normal'))
    assert.deepEqual(header.sizes,['16px','23px','12px'])
    assert.equal(header.headingWeight,'680')
    assert(Math.abs(header.spacing+.07)<.0001)
    assert.deepEqual(header.margins,[172,172,172,172])
    assert.deepEqual(header.pixels,[[9,141,235],[245,208,0],[255,52,61]])
    if(a==='housebot'){
     await act(p,'turn');await act(p,'layers')
     await act(p,'go:cameras');await snap('cameras');await act(p,'zoom')
     await act(p,'go:intercom');await act(p,'call');await snap('intercom')
     await act(p,'mute');await act(p,'sound');await act(p,'call')
     await act(p,'go:more');await act(p,'go:stats');await act(p,'range:Week');await snap('activity')
    }else{
     await act(p,'go:tasks');await act(p,'task:new')
     const title='Check acoustic coverage '+size+' '+motion
     await p.fill('input[name=title]',title);await click(p,'dialog [type=submit]')
     await p.locator('dialog').waitFor({state:'hidden'})
     await p.locator('main .row strong').filter({hasText:title}).waitFor();await snap('tasks')
     const content='Sample draft '+size+' '+motion
     await act(p,'go:chat');await p.fill('#compose textarea',content);await click(p,'#compose button')
     await p.locator('.chat article p').filter({hasText:content}).waitFor()
    }
    await act(p,'go:devices');await snap(a+'-devices')
    await act(p,'pair');await act(p,a==='housebot'?'sample:mic':'sample:host')
    await p.locator('canvas.qr').waitFor();await snap(a+'-qr');await act(p,'read')
    await p.locator('[data-do=approve]').waitFor();await snap(a+'-approval')
    await act(p,'approve')
    await p.getByText('Both apps will show this device.').waitFor()
    await p.getByText('Done',{exact:true}).click()
    await click(p,'[data-do^="device:"]')
    const words='Shared desk microphone on an adjustable mount by the north window'
    await p.fill('input[name=name]',words);await snap(a+'-form')
    await click(p,'dialog [type=submit]')
    await p.getByText(words,{exact:true}).first().waitFor()
    await check(p,'long-row-'+a,false)
    await p.locator('.row').last().scrollIntoViewIfNeeded()
    await p.evaluate(()=>scrollTo(0,0))
   }
   await p.context().close()
  }
 }
 const socket=createServer()
 await new Promise(ok=>socket.listen(0,'127.0.0.1',ok))
 const port=socket.address().port
 await new Promise(ok=>socket.close(ok))
 const origin='http://127.0.0.1:'+port
 await initialize(temp,origin,port)
 service=await serve({folder:temp})
 const invite=await service.ownerQR()
 const owner=await page(service),sensor=await page(service,'desktop')
 await owner.goto(invite.url);await ready(owner)
 await sensor.addInitScript(()=>{Object.defineProperty(navigator.mediaDevices,'enumerateDevices',{value:async()=>[{kind:'audioinput'}]})})
 await sensor.goto(origin+'/device/');await sensor.locator('canvas').waitFor()
 await check(sensor,'desktop-unpaired-device')
 const png=await sensor.locator('canvas').evaluate(c=>c.toDataURL())
 await owner.evaluate(async png=>{
  const img=new Image();img.src=png;await img.decode()
  const c=document.createElement('canvas');c.width=img.width;c.height=img.height
  const paint=()=>c.getContext('2d').drawImage(img,0,0)
  paint()
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
   const stream=c.captureStream(10),t=setInterval(paint,90)
   setTimeout(()=>clearInterval(t),8000);return stream
  }})
 },png)
 await act(owner,'pair')
 await owner.locator('[data-do=approve]').waitFor()
 await check(owner,'mobile-live-approval')
 await act(owner,'approve')
 await sensor.locator('[name=name]').waitFor()
 await sensor.fill('[name=name]','Window microphone')
 assert.equal(await sensor.locator('[name=roomHint]').evaluate(e=>e.required),false)
 await click(sensor,'[type=submit]')
 await sensor.getByText('Window microphone').waitFor()
 await sensor.reload();await sensor.getByText('Window microphone').waitFor()
 await owner.reload();await ready(owner);await act(owner,'go:devices')
 await owner.getByText('Window microphone').waitFor()
 await check(owner,'mobile-clean-devices')
 assert.equal((await fetch(origin+'/harness/')).status,404)
 assert.equal((await fetch(origin+'/api/owner',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({op:'devices.list'})})).status,403)
 await service.close()
 service=await serve({folder:temp})
 await sensor.reload();await sensor.getByText('Window microphone').waitFor()
 await owner.reload();await owner.getByText('Window microphone').waitFor()
 assert.deepEqual(errors,[])
 console.log('PASS: clean install, generated QR pixels, fresh owner and browser, capability registration, durable restart, harness absent')
}finally{
 await browser.close();await preview.close()
 if(service)await service.close()
 await rm(temp,{recursive:true,force:true})
}
