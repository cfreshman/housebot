import {pathToFileURL,fileURLToPath} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE));
import {readFile} from 'node:fs/promises';import assert from 'node:assert/strict';
const p=fileURLToPath(new URL('../modules/station/experimental',import.meta.url));
const raw=await readFile(p+'/generic/index.html','utf8');
const files=[...raw.matchAll(/<link\b[^>]*href="([^"]+\.css)"[^>]*>/g)].map(m=>m[1]);
const base=await Promise.all(files.map(async s=>{const f=s.split('/').pop();return [f,await readFile(f==='station-generic.css'?p+'/generic/'+f:p+'/'+f,'utf8')]}));
const html=raw.replace(/<link\b[^>]*>/g,'').replace(/<script\b[^>]*>[\s\S]*?<\/script>/g,'');
const candidate=base.find(([f])=>f==='station-generic.css')[1];
const source=await readFile(p+'/station-housebot.mjs','utf8');assert.match(source,/innerHeight-top-bottom/);
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,headless:true,args:['--disable-gpu']});
try{const page=await browser.newPage({viewport:{width:1920,height:1080}});await page.route('**/*',r=>r.abort());
async function render(css,w,h){await page.setViewportSize({width:w,height:h});await page.setContent(html.replace('</head>','<style>'+base.map(([f,s])=>f==='station-generic.css'?css:s).join('\n')+'</style></head>'));return await page.evaluate(()=>{const q=id=>document.getElementById(id),grid=document.querySelector('.body-grid'),station=document.querySelector('.station');grid.hidden=false;q('station-housebot-view').hidden=true;q('hb-home-jarvis-host').append(q('hb-jarvis-strip'));const top=grid.getBoundingClientRect().top,bottom=parseFloat(getComputedStyle(station).paddingBottom)||0;grid.style.setProperty('--station-main-available',Math.max(120,innerHeight-top-bottom)+'px');const b=e=>{const r=e.getBoundingClientRect();return{x:r.x,y:r.y,w:r.width,h:r.height,b:r.bottom,r:r.right}};return{grid:b(grid),middle:b(q('hb-home-jarvis-host')),hero:b(document.querySelector('.generic-visualizer-hero')),strip:b(q('hb-jarvis-strip')),left:b(document.querySelector('.generic-left-stack')),right:b(document.querySelector('.generic-right-stack')),stop:b(q('hb-jarvis-control')),gap:parseFloat(getComputedStyle(grid).gap),scroll:document.documentElement.scrollWidth,ids:[document.querySelectorAll('#hb-jarvis-strip').length,document.querySelectorAll('#hb-mic-strip').length,document.querySelectorAll('#hb-jarvis-control').length]}})}
for(const [w,h] of [[1920,1080],[1120,720],[1120,800],[390,844]]){
const after=await render(candidate,w,h);
assert(Math.abs(after.hero.w-after.hero.h)<1,JSON.stringify(after));assert(Math.abs(after.hero.r-after.strip.r)<1);assert(Math.abs(after.strip.y-after.hero.b-after.gap)<1);assert(after.stop.x>=after.strip.x&&after.stop.r<=after.strip.r);assert.deepEqual(after.ids,[1,1,1]);assert(after.scroll<=w+1);
if(w>850){assert(Math.abs(after.strip.b-after.grid.b)<1,JSON.stringify(after));assert(Math.abs(after.left.b-after.grid.b)<1);assert(Math.abs(after.right.b-after.grid.b)<1);assert(Math.abs(after.right.w-(after.grid.w-2*after.gap)*.214285714)<1);assert(Math.abs(after.hero.w-(after.grid.h-after.strip.h-after.gap))<1);assert(Math.abs(after.left.w+after.hero.w+after.right.w+2*after.gap-after.grid.w)<1);}
console.log(w,h,JSON.stringify(after));}
const room=await page.evaluate(()=>{const q=id=>document.getElementById(id);document.querySelector('.body-grid').hidden=true;q('station-housebot-view').hidden=false;q('hb-room-jarvis-host').append(q('hb-jarvis-strip'));const card=document.querySelector('.hb-main').getBoundingClientRect(),strip=q('hb-jarvis-strip').getBoundingClientRect();return{gap:strip.top-card.bottom,one:document.querySelectorAll('#hb-jarvis-control').length,height:strip.height}});assert(room.gap>=0&&room.one===1&&room.height===66);console.log('Room shared strip unchanged',room);
}finally{await browser.close()}
