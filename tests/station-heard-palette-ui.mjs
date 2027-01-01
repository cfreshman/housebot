import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {join} from 'node:path'
const out=fileURLToPath(new URL('../modules/station/experimental/',import.meta.url)),base=out,source=await readFile(join(out,'station-housebot.mjs'),'utf8')
const start=source.indexOf('export function houseMicPath('),end=source.indexOf('let houseMicSource=',start),raw=source.slice(start,end).replaceAll('export function ','function ')
const helper=new Function(raw+'\nreturn houseHeardCaption')()
const now=1798810000000,t=now-900000,h={text:'Neutral sample',at:now,endAt:t}
assert.equal(helper({...h,endAt:t+1},'M0 0',now).text,'HEARD: Neutral sample')
assert.equal(helper(h,'M0 0',now),null)
assert.equal(helper({...h,at:now+500,endAt:t},'M0 0',now),null,'later completion does not extend capture deadline')
assert.equal(helper({text:'Neutral sample',at:now},'M0 0',now),null,'no final timestamp')
assert.equal(helper({text:'Neutral sample',partial:true,at:t+1},'M0 0',now).text,'HEARD: Neutral sample')
assert.equal(helper({text:'Neutral sample',partial:true,at:t},'M0 0',now),null)
assert.equal(helper({...h,endAt:now+1001},'M0 0',now),null)
assert.equal(helper({...h,endAt:now},'',now),null)
assert.equal(helper({text:'',endAt:now},'M0 0',now).text,'HEARD: No words recognized')
const html=(await readFile(join(out,'generic/index.html'),'utf8')).replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace(/<link\b[^>]*>/gi,'')
const css=await readFile(join(out,'station-housebot.css'),'utf8'),before=css,core=await readFile(join(base,'station.css'),'utf8'),genericOld=await readFile(join(out,'generic/station-generic.css'),'utf8'),generic=await readFile(join(out,'generic/station-generic.css'),'utf8'),sourceOld=source
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE))
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_EXECUTABLE})
try{
 const p=await browser.newPage({viewport:{width:1920,height:1080}})
 await p.route('**/*',r=>r.abort())
 const init=async(src,styles,layout)=>{
  await p.setContent(html);await p.addStyleTag({content:core});await p.addStyleTag({content:layout});await p.addStyleTag({content:styles})
  const raw=src.slice(src.indexOf('export function houseMicPath('),src.indexOf('let houseMicSource=',src.indexOf('export function houseMicPath('))).replaceAll('export function ','function ')
  const mid=src.slice(src.indexOf('const homeJarvisHost='),src.indexOf('function measureMainHeight('))
  await p.evaluate(({raw,mid})=>{
   const q=id=>document.getElementById(id),full=q('station-housebot-view');
   window.fixture=new Function('q','full',`let houseMicFallback=null,latest=null;\n${raw}\n${mid}\nreturn {render:renderHouseMic,place:placeJarvisStrip,full,mainGrid,strip:jarvisStrip};`)(q,full)
   const wake=document.createElement('span');wake.className='hb-wake-feedback';wake.dataset.state='idle';wake.textContent='Neutral status';q('hb-mic-strip').append(wake)
  },{raw,mid})
 }
 const render=async(when,event,room=false)=>p.evaluate(({when,event,room})=>{
   const f=window.fixture;f.full.hidden=!room;f.mainGrid.hidden=room;f.place()
   const prev=Date.now;Date.now=()=>when;
   try{f.render({phase:'ready',metricFresh:true,at:when,points:[{at:when,rms:300,cleanRms:100,aecMode:'active',wakeRawScore:.4,wakeScore:.3,wakeThreshold:.6}],housebotWake:{heard:event}})}finally{Date.now=prev}
   const q=id=>document.getElementById(id),label=q('hb-jarvis-heard-caption'),wake=q('hb-mic-strip').querySelector('.hb-wake-feedback')
   const color=(id,key)=>q(id)?getComputedStyle(q(id))[key]:null
   return {host:f.strip.parentElement.id,stripHeight:f.strip.getBoundingClientRect().height,micHeight:q('hb-mic-strip').getBoundingClientRect().height,legendHeight:q('hb-mic-caption-row')?.getBoundingClientRect().height||0,legend:!!q('hb-mic-caption-row'),rawPath:!!q('hb-mic-path').getAttribute('d'),cleanPath:!!q('hb-mic-clean').getAttribute('d'),stopRight:q('hb-jarvis-control').getBoundingClientRect().right,stripRight:f.strip.getBoundingClientRect().right,labelHidden:label.hidden,text:label.textContent,title:label.title,
    raw:color('hb-mic-path','stroke'),rawLabel:color('hb-mic-raw-caption','color'),clean:color('hb-mic-clean','stroke'),cleanLabel:color('hb-mic-clean-caption','color'),heard:color('hb-mic-jarvis-heard','stroke'),heardLabel:color('hb-jarvis-heard-caption','color'),idle:getComputedStyle(wake).color,unavailable:color('hb-mic-unavailable','color')}
 },{when,event,room})
 await init(source,css,generic)
 for(const room of [false,true]){
   const event={text:'Neutral test',endAt:t+1,at:now,points:[]}
   const live=await render(now,event,room);assert.equal(live.host,room?'hb-room-jarvis-host':'hb-home-jarvis-host');assert.equal(live.text,'HEARD: Neutral test');assert.equal(live.title,'Neutral test');assert(!live.labelHidden)
   assert(!live.legend&&live.rawPath&&live.cleanPath);assert.equal(live.stripHeight,66);assert.equal(live.micHeight,46);assert.equal(Math.round(live.stripRight-live.stopRight),14);for(const k of ['raw','idle','unavailable'])assert.equal(live[k],'rgb(9, 141, 235)',k)
   for(const k of ['clean'])assert.equal(live[k],'rgb(245, 208, 0)',k)
   assert.equal(live.heard,'rgb(255, 52, 61)');assert.equal(live.heardLabel,'rgb(255, 255, 255)');console.log(JSON.stringify(live))
   const expired=await render(now+1,event,room);assert(expired.labelHidden);assert.equal(expired.text,'');assert.equal(expired.title,'')
   const poll=await render(now+5000,{...event,at:now+5000},room);assert(poll.labelHidden);assert.equal(poll.text,'')
   const partial=await render(now,{text:'Neutral partial',partial:true,at:t+1,points:[]},room);assert(!partial.labelHidden)
   const missing=await render(now,{text:'Neutral missing',at:now,points:[]},room);assert(missing.labelHidden)
 }
 const detected=await p.evaluate(()=>{const wake=document.querySelector('#hb-mic-strip .hb-wake-feedback');wake.dataset.state='detected';return getComputedStyle(wake).color})
 assert.equal(detected,'rgb(255, 52, 61)')
 console.log('PASS exact actual renderer + existing shared Main/Room strip markup: 899999ms visible, 900000ms hidden and title cleared, polling never refreshes capture deadline, no missing-timestamp label; current raw and neutral status exact #098DEB, AEC #F5D000, HEARD white/detection #FF343D. No RAW/AEC legend, both waveforms retained, outer66px and graph46px, Stop right inset14px preserved. Generated timestamps only.')
}finally{await browser.close()}
