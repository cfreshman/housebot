// Render a fresh, unmodified sample home for each viewport using the same browser harness.
import {serve} from '../tools/service.mjs'
import {pathToFileURL} from 'node:url'
import {mkdir} from 'node:fs/promises'
import {join} from 'node:path'
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE?pathToFileURL(process.env.PLAYWRIGHT_MODULE):'playwright-core')
const output=process.env.SCREENSHOTS
if(!output)throw Error('Set SCREENSHOTS to an external review directory')
await mkdir(output,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined})
try{
 for(const mobile of [true,false]){
  const s=await serve({preview:true,harness:true})
  try{
   const p=await browser.newPage({viewport:mobile?{width:393,height:793}:{width:1440,height:960},deviceScaleFactor:mobile?3:1,isMobile:mobile,hasTouch:mobile,reducedMotion:'reduce'})
   p.setDefaultTimeout(6000)
   const act=async k=>p.locator('[data-do="'+k+'"]').first().click()
   async function snap(label){
    await p.waitForTimeout(850)
    const path=join(output,(mobile?'mobile-':'desktop-')+label)
    await p.screenshot({path:path+'.png'})
    if(mobile)await p.screenshot({path:path+'-css.png',scale:'css'})
   }
   for(const [app,views] of [['housebot',['room','cameras','intercom','stats','knowledge','devices']],['harness',['agents','tasks','chat','table','automations']]]){
    for(const view of views){
     await p.goto(s.origin+'/'+app+'/#'+view)
     await p.locator('main h1').waitFor()
     if(view==='intercom')await act('call')
     if(view==='tasks')await act('task:new')
     if(view==='table')await act('note:0')
     if(view==='automations')await act('schedule:new')
     await snap(view)
     if(view==='devices'){
      await p.locator('.row').first().click();await snap('details');await act('close')
      await act('pair');await snap('choose')
      await act('sample:mic');await p.locator('canvas').waitFor();await snap('code')
      await act('read');await p.locator('[data-do=approve]').waitFor();await snap('approve')
      await act('approve');await p.getByText('Both apps will show this device.').waitFor();await snap('paired')
     }
     if(await p.locator('dialog[open]').count())await act('close')
    }
   }
   await p.close()
  }finally{await s.close()}
 }
}finally{await browser.close()}
