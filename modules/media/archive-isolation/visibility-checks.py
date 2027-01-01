from pathlib import Path
p=Path('visibility-test.mjs');s=p.read_text()
s=s.replace("await Promise.race([startSurface(src),delay(25000).then(()=>{throw Error('surface deadline')})])","let deadline;try{await Promise.race([startSurface(src),new Promise((_,rej)=>deadline=setTimeout(()=>rej(Error('surface deadline')),25000))])}finally{clearTimeout(deadline)}")
s=s.replace("await peer.exposeFunction('receiveForTest'", """await peer.exposeFunction('noteClose',m=>event('peer-status',{why:m.reason}))
 await peer.exposeFunction('receiveForTest'""").replace('window.rx=createOwnerDirectPcmReceiver({renewLease','window.rx=createOwnerDirectPcmReceiver({onReceipt:m=>{if(!m.active&&m.reason)void noteClose(m)},renewLease')
s=s.replace("""await src.evaluate(()=>window.dispatchEvent(new Event('pagehide')));await delay(300)
  assert(!(await snap()).live)""","""if(process.env.PREVIEW){
   await src.getByRole('button',{name:'Stop sharing sensors',exact:true}).tap({timeout:3500})
   await delay(400);const stop=await snap();assert(stop.live)
   await src.evaluate(()=>{Object.defineProperty(document,'hidden',{get:()=>true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))})
   await delay(350);assert(!(await snap()).live)
   await src.evaluate(()=>{delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))});await delay(1100)
   const done=await snap();assert(!done.live);assert.equal(done.opened,1);assert.equal(done.acks,stop.acks)
   console.log('unshared preview stopped and stayed off')
  }else{
   await src.evaluate(()=>window.dispatchEvent(new Event('pagehide')));await delay(300)
   assert(!(await snap()).live);console.log('pagehide released stream')
  }""")
s=s.replace("assert.equal(report.directEpochs,1)","assert.equal(report.directEpochs,1)")
p.write_text(s)

