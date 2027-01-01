// All identities, files, roster entries, conversations and deliveries are disposable.
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'
import {mkdtemp,writeFile,rm,mkdir} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {createServer} from 'node:net'
import assert from 'node:assert/strict'
import {serve} from '../tools/service.mjs'
import {initialize} from '../tools/bootstrap.mjs'
import {identity} from '../packages/wire/identity.mjs'
import {prepareDisplay} from '../packages/enrollment/display.mjs'
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE?pathToFileURL(process.env.PLAYWRIGHT_MODULE):'playwright-core')
const out=process.env.SCREENSHOTS
if(out)await mkdir(out,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,headless:true,args:['--disable-background-networking','--mute-audio']})
const testMembers=[{key:'scout',name:'Scout',role:'Worker',model:'Local model',host:'Studio',status:'Ready'},
 {key:'relay',name:'Relay',role:'Coordinator',host:'Home server',busy:true,status:'Working'},
 {key:'map',name:'Atlas',role:'Mapping',host:'Workshop',available:false,status:'Offline'}]
async function run(mobile,motion){
 const folder=await mkdtemp(join(tmpdir(),'housebot-ui-harness-'))
 const listener=createServer()
 await new Promise(ok=>listener.listen(0,'127.0.0.1',ok))
 const port=listener.address().port,origin='http://127.0.0.1:'+port
 await new Promise(ok=>listener.close(ok))
 const config=await initialize(folder,origin,port)
 await writeFile(join(folder,'home.json'),JSON.stringify({...config,harness:true}))
 const sends=[],errors=[]
 const adapters={roster:async()=>testMembers,deliver:async data=>{sends.push(data);return {id:data.id,receipt:'generated-ack'}}}
 let server=await serve({folder,adapters})
 const open=async()=>{
  const ctx=await browser.newContext({viewport:mobile?{width:393,height:793}:{width:1440,height:960},deviceScaleFactor:mobile?3:1,isMobile:mobile,hasTouch:mobile,reducedMotion:motion})
  await ctx.route('**/*',r=>new URL(r.request().url()).origin===origin?r.continue():r.abort())
  const p=await ctx.newPage()
  p.setDefaultTimeout(6500)
  p.on('pageerror',e=>{errors.push(e.message);console.error(e.message)})
  const url=(await server.ownerQR()).url
  await p.goto(url)
  await p.locator('main h1').waitFor()
  await p.goto(origin+'/harness/')
  await p.locator('.person').first().waitFor()
  return p
 }
 const p=await open(),other=await open()
 const doClick=async l=>mobile?l.first().tap():l.first().click()
 const click=s=>doClick(p.locator(s))
 const act=op=>click('[data-do="'+op+'"]')
 const field=(name,v)=>p.locator('dialog [name="'+name+'"]').first().fill(v)
 const see=s=>p.getByText(s,{exact:true}).first().waitFor()
 const submit=async()=>{await click('dialog [type=submit]');await p.locator('dialog').waitFor({state:'hidden'})}
 const snap=async name=>{
  if(!await p.locator('dialog[open]').count())await p.evaluate(()=>scrollTo(0,0))
  if(out&&motion==='reduce')await p.locator('#toast').waitFor({state:'hidden'})
  await p.waitForTimeout(440)
  const status=await p.evaluate(()=>({
    width:document.documentElement.scrollWidth-innerWidth,
    dialog:document.querySelector('dialog[open]')?.scrollWidth-document.querySelector('dialog[open]')?.clientWidth||0,
    time:getComputedStyle(document.querySelector('.enter')).animationDuration}))
  if(out&&motion==='reduce'){
   const base=join(out,(mobile?'mobile-':'desktop-')+'workspace-'+name)
   await p.screenshot({timeout:30000,path:base+'.png'})
   if(mobile)await p.screenshot({timeout:30000,path:base+'-css.png',scale:'css'})
  }
  assert.equal(status.width,0,name);assert(status.dialog<=1,name+' dialog '+status.dialog);assert.equal(status.time,'0.4s')
  console.log('OK',name,mobile?'touch':'desktop',motion)
 }
 try{
  await act('member:0')
  await p.locator('.focus h2').filter({hasText:'Scout'}).waitFor()
  await act('agentTask');await field('title','Compare microphone timing')
  await click('dialog details summary');await field('goal','Measure the audio path')
  await field('accept','Check every source\nConfirm the clock domain')
  await submit()
  await see('Compare microphone timing')
  await snap('agents')
  await act('editTrack:new')
  await field('title','Room timing')
  await field('objective','Compare the placement and clock evidence.')
  await click('dialog [name=work]');await submit()
  await p.locator('main h1').filter({hasText:'Room timing'}).waitFor()
  await click('[data-do^="trackNote:"]')
  await field('text','Checked the microphone receipt.');await submit()
  await see('Checked the microphone receipt.')
  await snap('track')
  await click('main [data-do^="editTrack:"]')
  await p.selectOption('dialog [name=state]','paused');await submit()
  await p.reload()
  await see('Room timing')
  await act('go:agents')
  await act('member:0')
  await p.locator('.focus > h2').filter({hasText:'Scout'}).waitFor()
  await see('Room timing')
  await act('agentChat')
  await p.fill('#compose textarea','Review the timing report before the next test.')
  await click('#compose [type=submit]')
  await see('Review the timing report before the next test.')
  await click('[data-do^="reply:"]')
  await p.locator('#compose small').filter({hasText:'Replying to'}).waitFor()
  await p.fill('#compose textarea','Include the room microphone.')
  await click('#compose [type=submit]')
  await see('Include the room microphone.')
  assert.equal(sends.length,2)
  assert.equal(sends[1].reply,sends[0].id)
  await snap('chat')
  await click('[data-do^="messageNote:"]');await field('title','Room microphone');await submit()
  await p.locator('.memo').first().waitFor()
  await act('note:new');await field('title','Source clocks');await field('body','Keep arrival separate from capture.');await submit()
  await snap('table')
  const memo=p.locator('.memo').first()
  const size=await memo.boundingBox()
  assert(size.width>150,'Use the full stored note width')
  await p.mouse.move(size.x+22,size.y+24)
  await p.mouse.down();await p.mouse.move(size.x+42,size.y+38,{steps:8})
  await p.mouse.up()
  await see('Position saved')
  await p.reload()
  await memo.waitFor()
  const savedX=await memo.evaluate(el=>Number.parseFloat(el.style.left))
  assert(savedX>0,'Dragged position persisted')
  await act('newTable');await field('name','Room checks');await field('description','Placement and calibration');await submit()
  await act('note:new');await field('title','Workstation microphone');await field('body','Compare after repositioning the stand.');await submit()
  await p.locator('.memo').waitFor()
  await act('note:0');await field('x','125');await submit()
  await act('go:more');await act('go:projects');await act('project:new')
  await field('title','Studio calibration');await field('origin','Room survey');await field('ref','Revision 1');await submit()
  await act('projectFile')
  const source='Calibration notes\n'+'record\n'.repeat(11000)+'Last sample passed.'
  await p.locator('[type=file]').setInputFiles({name:'observations.md',mimeType:'text/markdown',buffer:Buffer.from(source)})
  await submit()
  await see('observations.md')
  await act('projectNote');await field('text','Use the shared observation clock for comparisons.');await submit()
  await act('projectTask');await field('title','Verify placement');await submit()
  await see('Verify placement')
  await snap('project')
  await act('projectFind');await field('query','Last sample');await click('dialog [type=submit]');await act('match:0')
  await see('Last sample passed.');await act('close')
  await act('seal');await submit();await see('Immutable')
  await act('go:tasks')
  await act('filterPlan:')
  await see('Compare microphone timing')
  await doClick(other.locator('[data-do="go:tasks"]'))
  await doClick(other.getByText('Compare microphone timing',{exact:true}))
  await doClick(p.getByText('Compare microphone timing',{exact:true}))
  await p.selectOption('dialog [name=state]','doing')
  await field('priority','85')
  await submit()
  await other.locator('dialog [name=title]').fill('Stale title')
  await doClick(other.locator('dialog [type=submit]'))
  await other.locator('dialog [role=alert]').filter({hasText:/changed|refresh|current|task/i}).waitFor()
  await doClick(p.getByText('Compare microphone timing',{exact:true}))
  await click('[data-do^="timeline:"]');await field('text','Reviewed both channels.')
  await click('dialog [type=submit]');await see('Reviewed both channels.')
  await snap('notes');await act('close')
  await act('go:more');await act('go:automations');await act('schedule:new')
  await field('title','Review observation freshness')
  await snap('schedule')
  await submit();await see('Review observation freshness')
  await act('schedule:0');await click('[name=enabled]');await submit()
  await p.locator('.row .badge').filter({hasText:'Paused'}).first().waitFor()
  await act('go:more');await act('go:settings')
  await act('preferences')
  await field('displayName','Studio owner')
  await p.selectOption('dialog [name=defaultView]','tasks')
  await p.selectOption('dialog [name=sort]','priority')
  await snap('preferences');await submit();await see('Studio owner')
  await act('go:chat');await p.selectOption('[name=channel]','local')
  await p.locator('h2').filter({hasText:'Personal notes'}).waitFor()
  await p.fill('#compose textarea','Draft after restart')
  await act('saveDraft');await see('Draft saved')
  assert.equal(await p.inputValue('#compose textarea'),'Draft after restart')
  await p.reload();await p.locator('#compose textarea').waitFor()
  assert.equal(await p.inputValue('#compose textarea'),'Draft after restart')
  await server.close();server=await serve({folder,adapters})
  await p.goto(origin+'/harness/')
  await see('Compare microphone timing');await snap('tasks')
  await act('go:chat');await p.locator('#compose textarea').waitFor()
  assert.equal(await p.inputValue('#compose textarea'),'Draft after restart')
  await act('go:more');await act('go:projects');await see('Studio calibration')
  assert.equal(sends.length,2)
  assert.deepEqual(errors,[])
 }catch(e){
  console.error('UI failure:',await p.locator('body').innerText().then(x=>x.slice(-500)))
  throw e
 }finally{await p.context().close();await other.context().close();await server.close();await rm(folder,{recursive:true,force:true})}
}
try {
 for(const mobile of [true,false])for(const m of ['reduce','no-preference'])await run(mobile,m)
}finally{await browser.close()}
