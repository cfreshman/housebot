import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {serve} from '../tools/service.mjs'
import {mark,harnessNegativeMark} from '../packages/ui/brand.mjs'

test('shared vector keeps the exact seven vertices and 172-unit margins',async()=>{
 const svg=await readFile(new URL('../packages/ui/icons/housebot.svg',import.meta.url),'utf8')
 const theme=await readFile(new URL('../packages/ui/theme.css',import.meta.url),'utf8')
 const tokens=Object.fromEntries([...theme.matchAll(/(--[a-z-]+):\s*(#[a-f0-9]{3,6});/gi)].map(m=>[m[1],m[2]]))
 assert.equal(mark(tokens),svg.trim())
 const negative=await readFile(new URL('../packages/ui/icons/harness-260/harness-icon.svg',import.meta.url),'utf8');assert.equal(harnessNegativeMark(tokens),negative.trim())
 const previous=await readFile(new URL('../packages/ui/icons/harness-256/harness-icon.svg',import.meta.url),'utf8');assert.equal(mark({...tokens,'--background':'#fff'}),previous.trim())
 const current=await readFile(new URL('../packages/ui/icons/harness-icon.svg',import.meta.url),'utf8');assert.equal(current,previous)
 assert(!svg.includes('<text'))
 const faces=[...svg.matchAll(/points="([^"]+)" fill="(#[^"]+)"/g)].map(m=>[m[1],m[2]])
 assert.deepEqual(faces,[
   ['512,172 172,368.299 512,564.598 852,368.299','#098DEB'],
   ['172,368.299 512,564.598 512,852 172,655.701','#F5D000'],
   ['512,564.598 852,368.299 852,655.701 512,852','#FF343D']
 ])
 const points=[...new Set(faces.flatMap(([s])=>s.split(' ')))].map(s=>s.split(',').map(Number))
 assert.equal(points.length,7)
 for(const i of [0,1]){
   assert.equal(Math.min(...points.map(p=>p[i])),172)
   assert.equal(1024-Math.max(...points.map(p=>p[i])),172)
 }
})

test('both web app manifests, SVG, ICO, Apple icon and variable font are served at their declared addresses',async t=>{
 const service=await serve({preview:true,harness:true})
 t.after(()=>service.close())
 async function get(path,mime){
   const r=await fetch(service.origin+path)
   assert.equal(r.status,200)
   assert.equal(r.headers.get('content-type').split(';')[0],mime)
   return Buffer.from(await r.arrayBuffer())
 }
 for(const app of ['housebot','harness']){
   const html=(await get('/'+app+'/','text/html')).toString()
   const href=html.match(/rel="manifest" href="([^"]+)"/)[1]
   const m=JSON.parse(await get(href,'application/manifest+json'))
   assert.equal(m.name,app==='housebot'?'housebot':'harness');assert.equal(m.short_name,m.name)
   assert(html.includes('<title>'+m.name+'</title>'));assert(html.includes('name="apple-mobile-web-app-title" content="'+m.name+'"'))
   for(const k of ['start_url','id','scope'])assert.equal(m[k],'/'+app+'/')
   assert.equal(m.background_color,'#130D21');assert.equal(m.theme_color,m.background_color)
   for(const icon of m.icons){
    const png=await get(icon.src,icon.type)
    assert.equal(png.readUInt32BE(16)+'x'+png.readUInt32BE(20),icon.sizes)
    assert.equal(icon.purpose,'any maskable')
    const file=(app==='harness'?'harness-':'')+'icon-'+png.readUInt32BE(16)+'.png'
    assert.deepEqual(png,await readFile(new URL('../packages/ui/icons/'+file,import.meta.url)))
   }
 }
 const svg=await get('/housebot.svg','image/svg+xml')
 assert(svg.toString().includes('viewBox="0 0 1024 1024"'))
 const ico=await get('/favicon.ico','image/x-icon')
 assert.equal(ico.readUInt16LE(4),3)
 for(const [i,n] of [16,32,48].entries())assert.equal(ico[6+i*16],n)
 const apple=await get('/apple-touch-icon.png','image/png')
 assert.equal(apple.readUInt32BE(16),180)
 const font=await get('/noto-sans-mono.ttf','font/ttf')
 assert(font.includes(Buffer.from('fvar'))&&font.includes(Buffer.from('wght')))
})

test('Agent portrait refresh cannot select the brand faces',async()=>{
 const {lockup}=await import('../packages/ui/brand.mjs')
 for(const app of ['housebot','harness']){
  assert.doesNotMatch(lockup(app),/data-face=/)
  assert.equal([...lockup(app).matchAll(/data-brand-face=/g)].length,3)
 }
})
