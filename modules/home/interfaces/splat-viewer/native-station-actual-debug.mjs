import {chromium} from 'playwright-core'
const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true,args:['--no-first-run','--disable-background-networking']})
try{
 const p=await browser.newPage({viewport:{width:1280,height:800}});const errors=[],statuses=[];p.on('pageerror',e=>errors.push(String(e)));p.on('response',r=>{if(r.url().includes('/api/housebot/video/'))statuses.push([r.request().method(),r.status()])})
 await p.addInitScript(()=>{try{localStorage.setItem('th.station.view','housebot')}catch{};window.__pcs=[];const PC=window.RTCPeerConnection;window.RTCPeerConnection=class extends PC{constructor(...a){super(...a);window.__pcs.push(this)}}})
 await p.goto('http://127.0.0.1:18773/');await p.evaluate(()=>{document.documentElement.dataset.crtSuspended='false';document.getElementById('station-housebot')?.click();document.dispatchEvent(new Event('station-display-power'))})
 await p.waitForFunction(()=>document.querySelector('#hb-cameras video')?.videoWidth===1920,null,{timeout:45000})
 const out=await p.evaluate(async()=>{
  const v=document.querySelector('#hb-cameras video'),o=v.parentElement.querySelector('.hb-native-overlay'),start=performance.now();let count=0,painted=0,first=null,last=null,age=[],samples=[],visibilityTransitions=0,lastVis=null
  const cb=(now,m)=>{count++;first??=now;last=now;if(!o.hidden)painted++;const vis=v.hidden;if(vis!==lastVis){visibilityTransitions++;lastVis=vis}const d=[o.dataset.delta,o.dataset.mae,o.dataset.good,o.dataset.reason,o.dataset.localMae];if(JSON.stringify(d)!==JSON.stringify(samples.at(-1)))samples.push(d);if(Number.isFinite(m.receiveTime))age.push(m.expectedDisplayTime-m.receiveTime);if(performance.now()-start<10000)v.requestVideoFrameCallback(cb)}
  v.requestVideoFrameCallback(cb);await new Promise(r=>setTimeout(r,10200));const ctx=o.getContext('2d'),stats=[];for(const pc of window.__pcs)for(const s of (await pc.getStats()).values())if(s.type==='inbound-rtp'&&s.kind==='video')stats.push({framesDecoded:s.framesDecoded,framesPerSecond:s.framesPerSecond,packetsLost:s.packetsLost})
  age.sort((a,b)=>a-b);return {width:v.videoWidth,height:v.videoHeight,frames:count,fps:(count-1)*1000/(last-first),overlayFrames:painted,samples,visibilityTransitions,strokeWidthCSS:ctx.lineWidth,dpr:devicePixelRatio,canvasPixelWidth:o.width,cssWidth:o.getBoundingClientRect().width,visible:!v.hidden,jpegHidden:v.parentElement.querySelector('img').hidden,receiveToDisplayMedian:age[Math.floor(age.length/2)],stats}
 })
 console.log(JSON.stringify({out,errors,statuses}))
}finally{await browser.close()}
