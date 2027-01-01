from health import *
k=R.parent/'kiosk-local-v21';u=R.parent/'realtime-audio-integration'
qr=R.parent/'sensor-qr-core'
dest=R/'continuity';dest.mkdir(exist_ok=True)
m=read(k/'sensor-v21/manifest.json')['sensors.mjs']
src=k/'public/sensors.mjs';name=dest/'sensors.mjs'
assert digest(src)==m['after']=='a802fcda54f4bad16e42c90e9a31df1f8e3843c4b3d496bcce2142245ea3d498'
s=src.read_text()
a=s.index(' function background(){stopShare(');b=s.index(' function saveResume',a)
s=s[:a]+""" // A hidden tab can continue an existing share. A preview or a
 // pending acquisition does not establish permission to share in the background.
 function background(leaving=true){
  if(leaving||!sharing)stopShare(undefined,{preserveIntent:true});
  for(const [k,s] of states){
   if(!leaving&&sharing&&desired.has(k)&&s.stream?.getTracks().some(t=>t.readyState==='live')&&
      (producers.has(k)||retryTimers.has(k)))continue;
   stop(k,{preserveIntent:true})
  }
  wake?.release().catch(()=>{});wake=null
 }
 function foreground(){
  if(closed||document.hidden)return;
  void refresh();void acquireWake();
  if(sharing&&desired.has('audio')&&ctx?.state==='suspended')void ctx.resume().catch(()=>{});
  if(desired.size)scheduleRestore(100)
 }
 on(document,'visibilitychange',()=>{if(document.hidden)background(false);else foreground()});
 on(window,'pagehide',()=>background(true));
 on(window,'pageshow',event=>{if(event.persisted)foreground()});
""" +s[b:]
# Retry only a stream that is still live. No change to hidden acquisition guards.
a='if(desired.has(key)&&!document.hidden&&s.stream?.getTracks().some'
assert s.count(a)==1
s=s.replace(a,'if(desired.has(key)&&s.stream?.getTracks().some')
s=s.replace("Not sharing. Camera and microphone previews are local.","Previews are local. Sharing can continue in the background.").replace("Not sharing. Previews remain local.","Sharing stopped. Previews are local.")
assert s.count('background();for(const l of listeners)')==1
s=s.replace("background();for(const l of listeners)","background(true);for(const l of listeners)")
name.write_bytes(s.encode())
(dest/'lock.json').write_text(json.dumps(dict(before=digest(src),after=digest(name),base=str(src),qr=read(qr/'qr-release.json'))))
t=(R/'browser-test.mjs').read_text()
t=t.replace(" const file=paths.find(existsSync)", """ if(n==='sensor-producers.mjs')paths.unshift(join(a,'sensor-v23/public',n))
 if(n==='sensors.mjs'&&process.env.NEW)paths.unshift(join(here,'continuity',n))
 if(['app.mjs','index.html','worker.js','style.css'].includes(n))paths.unshift(join(here,'../sensor-qr-core/after',n))
 const file=paths.find(existsSync)""")
t=t.replace("src=await browser.newPage(", "const context=await browser.newContext(").replace(" await initSurface(src", " src=await context.newPage();await initSurface(src")
t=t.replace('await startSurface(src)',"""await src.evaluate(()=>{const g=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);window.opens=0;navigator.mediaDevices.getUserMedia=async m=>{opens++;return g(m)}});
 await startSurface(src)""")
a=t.index(" const start=Date.now()");b=t.rindex("}finally{")
t=t[:a]+""" const snap=async()=>await src.evaluate(()=>({opened:opens,live:window.finish(),acks,hidden:document.hidden,sent:packetTimes.length,epochs:[...new Set(replies.map(x=>x.epoch))].length}))
 const before=await snap(),base=packets.length;
 const other=await context.newPage();await other.goto(originUrl()+'/blank');await other.bringToFront();await delay(250)
 const actualHidden=await src.evaluate(()=>document.hidden)
 if(!actualHidden)await src.evaluate(()=>{Object.defineProperty(document,'hidden',{get:()=>true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))})
 await delay(3400)
 const hidden=await snap(),count=packets.length-base;
 await src.bringToFront()
 if(!actualHidden)await src.evaluate(()=>{delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))})
 await delay(2000)
 const resumed=await snap()
 const report={actualHidden,before,hidden,resumed,hiddenCount:count,directEpochs:new Set(packets.map(x=>x[5])).size,events:evt.map(x=>x.type)}
 write('visibility.json',report);console.log(JSON.stringify(report))
 if(!process.env.NEW){assert(!hidden.live);returnTest: {}}
 else{
  assert(hidden.hidden&&hidden.live&&hidden.acks>before.acks&&hidden.sent>before.sent&&count>0)
  assert.equal(resumed.opened,1);assert.equal(resumed.epochs,1);assert.equal(report.directEpochs,1)
  await src.evaluate(()=>window.dispatchEvent(new Event('pagehide')));await delay(300)
  assert(!(await snap()).live)
 }
""" +t[b:]
t=t.replace(';returnTest: {}','')
t=t.replace(" const paths=[join(k,'public',n)", " if(pathname==='/jsQR.js'){res.writeHead(200,{'Content-Type':'application/javascript'});return res.end(readFileSync(join(here,'../sensor-qr-core/before/jsQR.js')))}"+chr(10)+" const paths=[join(k,'public',n)")
t=t.replace(" if(!/^", " if(!/^")
t=t.replace(" if(pathname==='/jsQR.js')", " if(pathname==='/jsQR.js')")
t=t.replace(" if(!/^"+chr(92)+"/(?:housebot", " if(pathname!=='/jsQR.js'&&!/^"+chr(92)+"/(?:housebot")
(R/'visibility-test.mjs').write_text(t)
print(digest(name))

