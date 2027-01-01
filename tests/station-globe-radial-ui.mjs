import assert from 'node:assert/strict'
import {readFile,writeFile} from 'node:fs/promises'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {join,resolve,sep} from 'node:path'
const base=fileURLToPath(new URL('../modules/station/experimental/',import.meta.url)),out=join(base,'generic'),three=process.env.THREE_ROOT
const html=(await readFile(join(out,'index.html'),'utf8')).replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace('</body>','<script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script><script type="module" src="/globe.mjs"></script></body>')
const css=await readFile(join(base,'generic/station-generic.css')),src=await readFile(join(out,'station-generic.mjs'),'utf8')
const hook=`   window.fixtureSpinClock=()=>({spin:homeSpin,yaw});
   window.fixtureRotate=([angle,phase])=>{homeSpin=phase*Math.PI/180;
 const normal=home.position.clone().normalize(),lat=Math.asin(normal.y);
 tilt.rotation.x=angle===180?-lat:lat;globe.rotation.y=Math.atan2(-normal.x,normal.z)+angle*Math.PI/180;renderGlobe();
 const capture=()=>{const c=document.createElement('canvas');c.width=renderer.domElement.width;c.height=renderer.domElement.height;const g=c.getContext('2d');g.drawImage(renderer.domElement,0,0);return g.getImageData(0,0,c.width,c.height).data};
 const pix=capture();home.visible=false;renderer.render(scene,camera);const prior=capture();home.visible=true;renderGlobe();
 let changed=0,colors=[0,0,0],black=0;
 for(let i=0;i<pix.length;i+=4){if(pix[i]===prior[i]&&pix[i+1]===prior[i+1]&&pix[i+2]===prior[i+2])continue;changed++;for(const [j,RGB] of [[0,[255,52,61]],[1,[9,141,235]],[2,[245,208,0]]])if(RGB.every((x,k)=>Math.abs(pix[i+k]-x)<=2))colors[j]++;if(pix[i]<=3&&pix[i+1]<=3&&pix[i+2]<=3)black++;}
 const h=homeHalf,anchor=globe.worldToLocal(home.localToWorld(new THREE.Vector3(-h,-h,-h))),tip=globe.worldToLocal(home.localToWorld(new THREE.Vector3(h,h,h))),cube=home.children[0],line=home.userData.outline;
 return {changed,colors,black,anchor:anchor.length(),tip:tip.length(),anchorHeading:anchor.clone().normalize().dot(normal),tipHeading:tip.clone().normalize().dot(normal),edges:line.geometry.attributes.instanceStart.count,depth:cube.material.every(m=>m.depthTest&&m.depthWrite),lineDepth:line.material.depthTest,linewidth:line.material.linewidth,reference:GLOBE_COASTLINE_REFERENCE_WIDTH*renderer.getSize(new THREE.Vector2()).y/GLOBE_COASTLINE_REFERENCE_VIEWPORT,marker:'BoxGeometry'===cube.geometry.type,side:cube.geometry.parameters.width}
 };\n   let timer=0`
const block=src.slice(src.indexOf('// Original personal Station Webcast globe:')).replace('   let timer=0',hook)
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE))
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']})
try{
 const context=await browser.newContext({viewport:{width:1920,height:1080},reducedMotion:'reduce',geolocation:{latitude:35,longitude:-140}}),page=await context.newPage()
 let unknown=0,errors=[];page.on('pageerror',e=>{errors.push(String(e));console.log('PAGE ERROR',String(e).slice(0,250))})
 await page.route('**/*',async req=>{
  const u=new URL(req.request().url());if(u.hostname!=='fixture.invalid'){unknown++;return req.abort()}
  const f=u.pathname.split('/').pop()
  if(u.pathname==='/')return req.fulfill({body:html,contentType:'text/html'})
  if(u.pathname==='/globe.mjs')return req.fulfill({body:block,contentType:'text/javascript'})
  if(u.pathname.startsWith('/three/')){
   const path=resolve(three,u.pathname.slice('/three/'.length));assert(path.startsWith(resolve(three)+sep));return req.fulfill({body:await readFile(path),contentType:'text/javascript'})
  }
  if(u.pathname==='/station-generic/station-generic.css')return req.fulfill({body:css,contentType:'text/css'})
  if(f.endsWith('.css'))try{return req.fulfill({body:await readFile(join(base,f)),contentType:'text/css'})}catch{}
  if(f.endsWith('.woff2'))try{return req.fulfill({body:await readFile(fileURLToPath(new URL('../packages/ui/fonts/dm-sans.woff2',import.meta.url))),contentType:'font/woff2'})}catch{}
  return req.fulfill({status:404,body:''})
 })
 await context.grantPermissions(['geolocation'],{origin:'https://fixture.invalid'})
 const ready=async()=>{await page.waitForFunction(()=>document.querySelector('#webcast-globe').dataset.globeReady==='true',{},{timeout:15000});await page.waitForFunction(()=>document.querySelector('#webcast-globe').dataset.homeMarker==='true',{},{timeout:10000})}
 await page.goto('https://fixture.invalid/');await ready()
 const results=[]
 for(const angle of [0,55,90,180]){
   const visible=[0,0,0]
   for(const phase of [0,60,120,180,240,300]){
     const r=await page.evaluate(args=>window.fixtureRotate(args),[angle,phase])
     results.push({angle,phase,...r});console.log(angle,phase,JSON.stringify(r))
     assert(r.marker&&r.depth&&r.lineDepth&&Math.abs(r.anchor-1.803)<1e-8&&Math.abs(r.tip-(1.803+Math.sqrt(3)*r.side))<1e-8&&r.anchorHeading>1-1e-10&&r.tipHeading>1-1e-10)
     assert.equal(r.linewidth,r.reference)
     r.colors.forEach((x,i)=>visible[i]+=x)
     if(angle===0){assert.equal(r.edges,6);assert(r.colors.every(x=>x>10)&&r.black>0)}
     if(angle===180)assert.equal(r.changed,0)
     if(angle===90)assert(r.changed>0,'real protrusion visible at limb')
   }
   if(angle!==180)assert(visible.every(x=>x>10),'all three brand colors visible over full spin at each observed angle')
 }
 // Run the same production RAF for a genuine frame-clock increment. Use the
 // isolated generated browser's motion setting only; never the user's OS.
 await page.evaluate(()=>window.fixtureRotate([55,0]))
 const prior=await page.evaluate(()=>window.fixtureSpinClock())
 await page.emulateMedia({reducedMotion:'no-preference'})
 await page.waitForFunction(x=>window.fixtureSpinClock().spin<x.spin-.02,prior,{timeout:5000})
 const next=await page.evaluate(()=>window.fixtureSpinClock())
 assert(Math.abs((next.spin-prior.spin)/(next.yaw-prior.yaw)+4)<1e-6)
 await page.emulateMedia({reducedMotion:'reduce'})
 console.log('Actual production RAF advanced globe+spin at exact 4:1 angular rate')
 await context.clearPermissions();await page.waitForFunction(()=>!document.querySelector('#webcast-globe').dataset.homeMarker,{},{timeout:10000})
 await page.evaluate(()=>{const d=document.querySelector('.generic-dashboard');d.hidden=true;document.dispatchEvent(new Event('station-generic-view'))})
 await page.waitForFunction(()=>document.querySelector('#webcast-globe canvas')===null)
 assert.equal(unknown,0);assert.deepEqual(errors,[])
 console.log('PASS actual independent radial spin at generated 35-degree latitude across front/lateral/limb full cycle; all three colors visible, exact fixed anchor/tip, native rear occlusion, same coastline outline, production frame clock and cleanup; no current location/network.')
}finally{await browser.close()}
