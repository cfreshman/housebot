import {chromium} from '../pwa-browser-check/node_modules/playwright-core/index.mjs';
import {writeFileSync,renameSync} from 'node:fs';
import {join,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
const root=dirname(fileURLToPath(import.meta.url));
const url='http://127.0.0.1:18771/?follow';
const profile=join(root,'tv-profile');
function report(data){const p=join(root,'window-status.json'),tmp=p+'.tmp';writeFileSync(tmp,JSON.stringify({...data,at:Date.now()}));renameSync(tmp,p)}
const args=['--window-position=1920,0','--window-size=1920,1080','--no-first-run','--no-default-browser-check','--app='+url];
let context;
try{
 context=await chromium.launchPersistentContext(profile,{executablePath:'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',headless:false,viewport:null,args});
 let pages=context.pages();let page=pages.find(p=>p.url()===url)||pages[0]||await context.newPage();
 if(page.url()!==url)await page.goto(url,{waitUntil:'domcontentloaded'});
 const cdp=await context.newCDPSession(page),{windowId}=await cdp.send('Browser.getWindowForTarget');
 await cdp.send('Browser.setWindowBounds',{windowId,bounds:{windowState:'normal'}});
 await cdp.send('Browser.setWindowBounds',{windowId,bounds:{left:1920,top:0,width:1920,height:1080}});
 await page.waitForTimeout(700);
 await cdp.send('Browser.setWindowBounds',{windowId,bounds:{windowState:'fullscreen'}});
 await page.waitForTimeout(1200);
 const {bounds}=await cdp.send('Browser.getWindowBounds',{windowId});
 const facts=await page.evaluate(()=>({canvasCount:document.querySelectorAll('canvas').length,title:document.title,visibility:document.visibilityState}));
 report({state:'running',windowId,bounds,url:page.url(),...facts});
 page.on('close',()=>report({state:'window-closed'}));
 await new Promise(resolve=>context.on('close',resolve));
}catch(e){report({state:'failed',error:String(e.message).slice(0,300)});process.exitCode=1;await context?.close().catch(()=>{})}
