export function mountKioskMirror(surface,{client,onStatus=()=>{},enabled=()=>true}){
 let stopped=false,renderer=null,sourceId=null,busy=false,timer=null,mode=null,lastReport=0;
 function clear(){renderer?.close();renderer=null;surface.replaceChildren();mode=null}
 async function step(){
  if(stopped||busy)return;busy=true;
  try{
   if(!enabled()){clear();onStatus('Kiosk off');return}
   if(!sourceId){const r=await client.register([{key:'display-main',kind:'display'}]);sourceId=r.sources?.find(s=>s.kind==='display'&&s.key==='display-main')?.sourceId;if(!sourceId)throw Error('Display registration unconfirmed')}
   const r=await client.kioskSnapshot(sourceId);
   if(r.sourceId!==sourceId||r.type!=='kiosk-snapshot'||!Number.isFinite(r.observedAt))throw Error('Kiosk status missing');
   if(r.mode!=='music'){clear();mode=r.mode;surface.textContent='Kiosk '+r.mode+' mirror not available yet';onStatus('Kiosk '+r.mode+' mirror not available yet');return}
   if(mode!==r.mode||!renderer){clear();const {mountVisualizer}=await import('./kiosk/visualizer.js');if(stopped||!enabled())return;renderer=await mountVisualizer(surface);if(stopped||!enabled()){clear();return}mode=r.mode}
   renderer.accept(r.features);const frames=Number(surface.dataset.frames);if(Number.isSafeInteger(frames)&&frames>0&&Date.now()-lastReport>1500){lastReport=Date.now();await client.kioskReceipt(sourceId,frames)};onStatus('Kiosk music visualizer');
  }catch{clear();sourceId=null;onStatus('Kiosk unavailable')}
  finally{busy=false;if(!stopped)timer=setTimeout(step,500)}
 }
 void step();return {close(){stopped=true;clearTimeout(timer);clear()}}
}

