import {validDirectSdp} from './owner-direct-audio-receiver.mjs';import {validDirectPcmSdp} from './owner-direct-pcm-receiver.mjs';const isDirect=g=>['direct-webrtc','direct-webrtc-pcm'].includes(g?.transport),validSdp=(g,x,t)=>g?.transport==='direct-webrtc-pcm'?validDirectPcmSdp(x,t):validDirectSdp(x,t);
import {readFile} from 'node:fs/promises';import {join} from 'node:path';import {createRtcWriterClient} from './rtc-writer-client.mjs';
const wait=ms=>new Promise(r=>setTimeout(r,ms));
export async function createBackgroundTarget({context,displayPage}){
 if(!context||!displayPage||displayPage.isClosed())throw Error('Existing dedicated Chromium required');
 const displayUrl=displayPage.url(),before=new Set(context.pages()),session=await context.newCDPSession(displayPage);let targetId,receiver;
 try{const {targetInfo}=await session.send('Target.getTargetInfo');const browserContextId=targetInfo.browserContextId;({targetId}=await session.send('Target.createTarget',{url:'about:blank',background:true,...(browserContextId?{browserContextId}:{})}));for(let i=0;i<50&&!receiver;i++){for(const p of context.pages()){if(before.has(p)||p===displayPage||p.isClosed())continue;let q;try{q=await context.newCDPSession(p);const r=await q.send('Target.getTargetInfo');if(r.targetInfo.targetId===targetId)receiver=p}finally{await q?.detach().catch(()=>{})}if(receiver)break}if(!receiver)await wait(100)}
  if(!receiver||receiver===displayPage||displayPage.url()!==displayUrl)throw Error('Background target unavailable');return {page:receiver,async close(){try{await receiver.close()}finally{await session.detach().catch(()=>{})}}};
 }catch(e){if(targetId)try{await session.send('Target.closeTarget',{targetId})}catch{}await session.detach().catch(()=>{});throw e}
}
const pipe=String.raw`\\.\pipe\housebot-browser-fast-audio-v1`;
const exactSource=(m,g)=>m?.sourceId===g.sourceId&&m.sourceEpoch===g.sourceEpoch&&(m.epoch??m.rtcEpoch)===g.epoch;
export function createOwnerBackgroundAudioLifecycle({context,displayPage,origin,assetDirectory,sdkFile,workerFile,workletFile,trustedUrl,writerFactory=opts=>createRtcWriterClient(opts),clock=Date.now}){
 const local=new URL(origin),sfu=new URL(trustedUrl);if(local.protocol!=='http:'||local.hostname!=='127.0.0.1'||local.origin!==origin||!['wss:','ws:'].includes(sfu.protocol)||sfu.protocol==='ws:'&&sfu.hostname!=='127.0.0.1')throw Error('Exact existing local/owned SFU required');
 const root=origin+'/owner-sensor-audio/',pageUrl=root+'index.html';const assets=new Map([['sdk.js',sdkFile],['worker.mjs',workerFile],['pcm-tap.js',workletFile],['owner-audio-page.mjs',join(assetDirectory,'owner-audio-page.mjs')],['owner-direct-audio-receiver.mjs',join(assetDirectory,'owner-direct-audio-receiver.mjs')],['owner-direct-pcm-receiver.mjs',join(assetDirectory,'owner-direct-pcm-receiver.mjs')],['online-peer-clock.mjs',join(assetDirectory,'online-peer-clock.mjs')],['peer-marker-clock-proof.mjs',join(assetDirectory,'peer-marker-clock-proof.mjs')],['owner-chromium-audio-receiver.mjs',join(assetDirectory,'owner-chromium-audio-receiver.mjs')],['paired_audio_source_contract.mjs',join(assetDirectory,'paired_audio_source_contract.mjs')],['decoded-rtc-tap.mjs',join(assetDirectory,'decoded-rtc-tap.mjs')]]);
 const companion=sfu.protocol==='wss:'?'https://'+sfu.host:'http://'+sfu.host,csp="default-src 'none'; script-src 'self' blob:; connect-src 'self' "+sfu.origin+' '+companion+"; worker-src 'self' blob:; media-src 'self' blob:; style-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'";
 async function open({grant:g,offer,writerCapability,lease,onReceipt=()=>{},onInactive=()=>{}}){const direct=isDirect(g);if(g?.op!=='microphone.live.owner'||g.receiverOnly!==true||g.e2eeRequired!==true||g.video!==false||(direct?!validSdp(g,offer,'offer'):g.url!==trustedUrl)||!/^[a-f0-9]{64}$/.test(writerCapability||'')||typeof lease!=='function')throw Error('Exact owner audio epoch required');let writer,target,page,closed=false,leaseTimer=null;
  const remaining=()=>{const l=lease();return l?.allowed===true&&exactSource(l,g)?Math.max(0,Math.min(1500,Math.floor(l.validUntilUtcMs-clock()))):0};
  const close=async reason=>{if(closed)return;closed=true;clearInterval(leaseTimer);if(page&&!page.isClosed()){try{await Promise.race([page.evaluate(()=>window.housebotCloseOwnerAudio?.()),wait(500)])}catch{}}try{writer?.close()}finally{await target?.close().catch(()=>{})}if(reason)onInactive(reason)};
  try{if(!remaining())throw Error('Lease unavailable');writer=writerFactory({pipe,capability:writerCapability});await writer.start();target=await createBackgroundTarget({context,displayPage});page=target.page;const valid=({page:p,frame})=>!closed&&remaining()>0&&p===page&&frame===page.mainFrame()&&frame.url()===pageUrl;
   await page.route(root+'**',async route=>{const req=route.request(),u=new URL(req.url()),n=u.pathname.slice(new URL(root).pathname.length);if(closed||req.method()!=='GET'||u.origin!==origin||u.search||u.hash)return route.abort();let body,type;if(n==='index.html'){type='text/html';body='<!doctype html><meta charset="utf-8"><title>Owner audio receiver</title>'+(direct?'':'<script src="sdk.js"></script>')+'<script type="module" src="owner-audio-page.mjs"></script><body></body>'}else if(assets.has(n)){type='text/javascript';body=await readFile(assets.get(n))}else return route.abort();await route.fulfill({status:200,contentType:type,headers:{'Cache-Control':'no-store','Content-Security-Policy':csp,'Permissions-Policy':'microphone=(), camera=()','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'},body})});
   await page.exposeBinding('housebotOwnerLease',(src,m)=>valid(src)&&exactSource(m,g)?{allowed:true,epoch:g.epoch,sourceEpoch:g.sourceEpoch,validForMs:remaining()}:{allowed:false});
   // Keep the exact writer window. A page batch is transport framing only:
   // every original sample interval is validated and acknowledged independently.
   const pending=[];let writes=0;
   const allowed=(src,m)=>valid(src)&&m&&exactSource(m,g)&&m.publisherIdentity===g.publisherIdentity&&
     typeof m.pcm==='string'&&m.pcm.length<=43692&&/^[A-Za-z0-9+/]*={0,2}$/.test(m.pcm);
   function drain(){
    while(writes<3&&pending.length){
     const {src,m,resolve}=pending.shift();
     if(!allowed(src,m)){resolve({accepted:false,reason:'wrong-page-or-epoch'});continue}
     const {pcm,...meta}=m;writes++;
     let promise;
     try{promise=writer.offer(meta,Buffer.from(pcm,'base64'))}catch{promise=null}
     Promise.resolve(promise).then(resolve,()=>resolve({accepted:false,reason:'writer-unavailable'}))
        .finally(()=>{writes--;drain()})
    }
   }
   await page.exposeBinding('housebotOwnerDecodedPcm',async(src,input)=>{
    const multiple=Array.isArray(input),items=multiple?input:[input];
    if(!items.length||items.length>12||pending.length+items.length>36||
       (multiple&&!direct)||items.some(m=>!allowed(src,m))||
       items.reduce((n,m)=>n+m.pcm.length,0)>65600)
     return multiple?[]:{accepted:false,reason:'wrong-page-or-epoch'};
    const acks=items.map(m=>new Promise(resolve=>pending.push({src,m,resolve})));
    drain();return multiple?Promise.all(acks):acks[0]
   });
   await page.exposeBinding('housebotOwnerReceipt',(src,r)=>{if(src.page!==page||src.frame!==page.mainFrame()||src.frame.url()!==pageUrl||!exactSource(r,g)||closed)return false;if(r.active===false&&r.reason){void close(String(r.reason).slice(0,80));return true}if(!remaining())return false;onReceipt(r);return true});
   await page.goto(pageUrl,{waitUntil:'domcontentloaded'});await page.waitForFunction(()=>typeof window.housebotStartOwnerAudio==='function',null,{timeout:5000});if(displayPage.isClosed()||!remaining())throw Error('Owner source unavailable');let lastPush=0,pushing=false;leaseTimer=setInterval(()=>{if(!remaining()){void close('lease-expired');return}if(!pushing&&clock()-lastPush>=250){pushing=true;lastPush=clock();void page.evaluate(()=>window.housebotRefreshOwnerLease?.()).catch(()=>{}).finally(()=>pushing=false)}},100);leaseTimer.unref?.();const workletSource=await readFile(workletFile,'utf8'),workerSource=direct?null:await readFile(workerFile,'utf8');const answer=await page.evaluate(args=>window.housebotStartOwnerAudio(args),{grant:g,offer,workletSource,workerSource});if(direct&&!validSdp(g,answer,'answer'))throw Error('Exact direct answer unavailable');return {close:()=>close(),page,...(direct?{answer}:{})};
  }catch(e){await close();throw e}
 }
 return {open};
}