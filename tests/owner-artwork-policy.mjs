import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {runInNewContext} from 'node:vm'
import {pathToFileURL} from 'node:url'
const source=await readFile(new URL('../modules/relay/server/node-app.mjs',import.meta.url),'utf8')
const base=source.match(/^const baseCSP=("[^\n]+")$/m)
const owner=source.match(/^\s*const housebot=(.+)$/m)
const header=source.match(/'Content-Security-Policy':(housebot\?.+?),'Permissions-Policy':/)
assert.ok(base&&owner&&header,'existing owner policy and route branch must remain identifiable')
const baseCSP=runInNewContext(base[1]).replace('__TH_WS_ORIGIN__','wss://generated.example.test')
function policy(path){const housebot=runInNewContext(owner[1],{path}),setup=['/connect','/connect/'].includes(path);return runInNewContext(header[1],{CSP:baseCSP,housebot,setup})}
const expected=baseCSP.replace("worker-src 'self'","worker-src 'self' blob:").replace("script-src 'self'","script-src 'self' 'wasm-unsafe-eval'").replace("img-src 'self' blob: http: https:","img-src 'self' blob: data: https://i.scdn.co/image/")
for(const path of ['/housebot/','/housebot/index.html'])assert.equal(policy(path),expected)
for(const path of ['/','/index.html','/connect/','/ordinary.html','/housebot/guest/'])assert.equal(policy(path),baseCSP)
console.log('PASS exact existing owner route image-only policy; non-owner unchanged')
// Optional genuine browser policy verification using the repo's established external test module convention. All requests intercepted.
if(process.env.PLAYWRIGHT_MODULE){
 const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE));const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--disable-background-networking','--mute-audio']})
 try{const page=await browser.newPage();const requested=[];await page.route('**/*',async r=>{const u=r.request().url();if(u==='https://generated.example.test/'){await r.fulfill({headers:{'content-type':'text/html','content-security-policy':expected},body:'<!doctype html><img src="https://i.scdn.co/image/neutral-fixture"><img src="https://i.scdn.co/other/neutral-fixture"><img src="https://example.test/image/neutral-fixture">'});return}requested.push(u);if(u==='https://i.scdn.co/image/neutral-fixture'){await r.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><rect width="8" height="8" fill="purple"/></svg>'});return}await r.abort()});await page.goto('https://generated.example.test/',{waitUntil:'load'});assert.deepEqual(await page.locator('img').evaluateAll(x=>x.map(i=>i.naturalWidth)),[8,0,0]);assert.deepEqual(requested,['https://i.scdn.co/image/neutral-fixture']);console.log('PASS real browser neutral known-path image only, no external content fetch')}
 finally{await browser.close()}
}
