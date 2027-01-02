import assert from 'node:assert/strict'
import {readFile,writeFile} from 'node:fs/promises'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {join,resolve,sep} from 'node:path'
const base=fileURLToPath(new URL('../modules/station/experimental/',import.meta.url)),out=join(base,'generic'),three=process.env.THREE_ROOT
const html=(await readFile(join(out,'index.html'),'utf8')).replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace('</body>','<script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script><script type="module" src="/globe.mjs"></script></body>')
const css=await readFile(join(out,'station-generic.css')),src=await readFile(join(out,'station-generic.mjs'),'utf8')
const hook=`   window.fixtureSpinClock=()=>({orientation:home.quaternion.toArray(),yaw});
   window.fixtureSetLocation=coords=>setHome(coords);
   window.fixtureRotate=angle=>{
 const normal=home.position.clone().normalize(),lat=Math.asin(normal.y);
 tilt.rotation.x=angle===180?-lat:lat;globe.rotation.y=Math.atan2(-normal.x,normal.z)+angle*Math.PI/180;renderGlobe();
 const capture=()=>{const c=document.createElement('canvas');c.width=renderer.domElement.width;c.height=renderer.domElement.height;const g=c.getContext('2d');g.drawImage(renderer.domElement,0,0);return g.getImageData(0,0,c.width,c.height).data};
 const pix=capture();home.visible=false;renderer.render(scene,camera);const prior=capture();home.visible=true;renderGlobe();
 const others=globe.children.filter(o=>o!==home),visibility=others.map(o=>o.visible);others.forEach(o=>o.visible=false);renderGlobe();const flat=capture();others.forEach((o,i)=>o.visible=visibility[i]);renderGlobe();
 const referenceCounts=[0,0,0],matchedCounts=[0,0,0],interiorCounts=[0,0,0],interiorMatched=[0,0,0],mismatches=[];
 const W=renderer.domElement.width,H=renderer.domElement.height,exact=(p,i,RGB,t)=>RGB.every((x,k)=>Math.abs(p[i+k]-x)<=t);
 for(let i=0;i<flat.length;i+=4)for(const [j,RGB] of [[0,[255,52,61]],[1,[9,141,235]],[2,[245,208,0]]]){
   if(!exact(flat,i,RGB,2))continue;
   referenceCounts[j]++;
   const x=(i/4)%W,y=Math.floor(i/4/W);
   // Distinguish fully covered brand-colored interior from a one-pixel edge where
   // WebGL antialiasing composites the neighboring planet color.
   const interior=x>0&&x<W-1&&y>0&&y<H-1&&[-1,0,1].every(dy=>[-1,0,1].every(dx=>exact(flat,i+4*(dy*W+dx),RGB,2)));
   if(interior)interiorCounts[j]++;
   if(exact(pix,i,RGB,3)){matchedCounts[j]++;if(interior)interiorMatched[j]++;}
   else mismatches.push({color:j,interior,rgb:Array.from(pix.slice(i,i+3)),reference:Array.from(flat.slice(i,i+3))})
 }


 let changed=0,colors=[0,0,0],black=0;
 for(let i=0;i<pix.length;i+=4){if(pix[i]===prior[i]&&pix[i+1]===prior[i+1]&&pix[i+2]===prior[i+2])continue;changed++;for(const [j,RGB] of [[0,[255,52,61]],[1,[9,141,235]],[2,[245,208,0]]])if(RGB.every((x,k)=>Math.abs(pix[i+k]-x)<=3))colors[j]++;if(pix[i]<=3&&pix[i+1]<=3&&pix[i+2]<=3)black++;}
 const origin=globe.worldToLocal(home.localToWorld(new THREE.Vector3())),tip=globe.worldToLocal(home.localToWorld(new THREE.Vector3(0,0,1))),radial=origin.clone().normalize(),localNormal=tip.clone().sub(origin).normalize(),line=home.userData.outline,faces=home.children.filter(x=>x!==line);
 const vertices=faces.flatMap(x=>Array.from(x.geometry.attributes.position.array));const allZ=vertices.filter((_,i)=>i%3===2);
 return {changed,colors,black,referenceCounts,matchedCounts,interiorCounts,interiorMatched,mismatches,anchor:origin.length(),normal:localNormal.dot(radial),plane:allZ.every(z=>Math.abs(z)<1e-9),faces:faces.length,types:faces.map(f=>f.geometry.type),edges:line.geometry.attributes.instanceStart.count,depth:faces.every(f=>f.material.depthTest&&f.material.depthWrite&&f.material.side===THREE.FrontSide),facing:home.worldToLocal(camera.getWorldPosition(new THREE.Vector3())).z,lineVisible:line.visible,lineDepth:line.material.depthTest,linewidth:line.material.linewidth,reference:GLOBE_COASTLINE_REFERENCE_WIDTH*renderer.getSize(new THREE.Vector2()).y/GLOBE_COASTLINE_REFERENCE_VIEWPORT}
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
 const results=[];
 for(const [loc,angles] of (process.argv.includes('--edge-only')?[[{latitude:35,longitude:-100},[45,180]]]:[[{latitude:35,longitude:-140},[0,45,80,180]],[{latitude:35,longitude:-100},[0,45,75,180]]])){
 await page.evaluate(loc=>window.fixtureSetLocation(loc),loc);
 for(const angle of angles){
   const r=await page.evaluate(angle=>window.fixtureRotate(angle),angle);results.push(r);console.log(angle,JSON.stringify(r));
   assert(r.plane&&r.faces===3&&r.types.every(t=>t==='ShapeGeometry')&&r.depth&&r.lineDepth&&Math.abs(r.anchor-1.809)<1e-8&&r.normal>1-1e-10&&r.edges===6);
   assert.equal(r.linewidth,r.reference);assert.equal(r.lineVisible,r.facing>0);
   if(angle===0||angle===45){assert(r.colors.every(x=>x>8)&&r.black>0&&r.lineVisible);assert(r.referenceCounts.every(x=>x>8));assert(r.interiorCounts.every(x=>x>0));assert.deepEqual(r.interiorMatched,r.interiorCounts,'Whole brand-colored interior must render on planet');assert(r.mismatches.every(x=>!x.interior),'Only antialias edge pixels may composite against planet');}
   if(r.facing<=0)assert.equal(r.changed,0);
   if(angle===180)assert(r.facing<0&&r.changed===0);
 }}
 if(!process.argv.includes('--edge-only')){
 await page.evaluate(()=>window.fixtureRotate(45));
 const prior=await page.evaluate(()=>window.fixtureSpinClock());
 await page.emulateMedia({reducedMotion:'no-preference'});
 await page.waitForFunction(x=>window.fixtureSpinClock().yaw>x.yaw+.005,prior,{timeout:5000});
 const next=await page.evaluate(()=>window.fixtureSpinClock());
 assert.deepEqual(next.orientation,prior.orientation);
 await page.emulateMedia({reducedMotion:'reduce'});
 console.log('Actual globe RAF advances yaw; tangent mark does not spin independently');
 }
 await context.clearPermissions();await page.waitForFunction(()=>!document.querySelector('#webcast-globe').dataset.homeMarker,{},{timeout:10000})
 await page.evaluate(()=>{const d=document.querySelector('.generic-dashboard');d.hidden=true;document.dispatchEvent(new Event('station-generic-view'))})
 await page.waitForFunction(()=>document.querySelector('#webcast-globe canvas')===null)
 assert.equal(unknown,0);assert.deepEqual(errors,[])
 console.log('PASS actual flat tangent wordmark over generated fixture views: exact whole brand-color interior coverage, max surface+.003, six exterior edges, radial normal and rear occlusion, unchanged coastline width and globe motion; no actual location/network.')
}finally{await browser.close()}
