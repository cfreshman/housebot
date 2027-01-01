import {mountKioskSurface} from './surface-mirror.mjs?v=29';
import {validDataPacket,MUSIC_RENDERER,KIOSK_DATA_TYPE} from './kiosk-data-contract.mjs';
// The encoded surface remains the default and starts normally. A local mode
// overlays it only after a real local frame, never alters the Guest publisher.
export function mountHybridKiosk(surface,{client,enabled=()=>true,onStatus=()=>{},beforeReload=()=>{},onControl=()=>{},mountSurface=mountKioskSurface,loadRenderer=()=>import('./kiosk/visualizer.js?v=21').then(m=>m.mountVisualizer),now=()=>performance.now(),retryMs=180,requestWatchdogMs=1500,directReader=null,micOff=()=>false}){
 let stopped=false,renderer=null,displayId=null,epoch=null,sequence=-1,reading=false,timer=null,watchdog=null,framesTimer=null,last=0,mode=null,statusText='',localVisible=false,generation=0;
 const videoLayer=document.createElement('div'),localLayer=document.createElement('div');
 for(const e of [videoLayer,localLayer])e.style.cssText='position:absolute;inset:0;width:100%;height:100%;overflow:hidden;pointer-events:none';
 localLayer.style.visibility='hidden';localLayer.style.backgroundColor='#000';surface.dataset.kioskHybrid='true';surface.replaceChildren(videoLayer,localLayer);
 const stream=mountSurface(videoLayer,{client,enabled,beforeReload,onControl,onStatus:s=>{if(!localVisible)onStatus(s)}});
 let received=null,lastReport=0,lastFrames=0,lastSample=0,changes=0,hash=null;
 function take(r){received={epoch:r.epoch,sequence:r.sequence,at:now()};renderer.accept(r.data)}
 function onFrame(frames,gl,canvas){
  const t=now()
  if(!received||!enabled()||!localVisible||t-lastReport<400)return
  // Read only a thin strip of this shader canvas. Keep only a change counter.
  // No camera, screen, images or pixel values leave the display.
  if(changes<6&&t-lastSample>800&&canvas.width>16&&canvas.height>16){
   lastSample=t;const w=Math.min(640,canvas.width),buf=new Uint8Array(w*4);
   try{
    gl.readPixels(Math.floor((canvas.width-w)/2),Math.floor(canvas.height*.52),w,1,gl.RGBA,gl.UNSIGNED_BYTE,buf);
    let h=0;for(let i=0;i<buf.length;i+=4)h=(Math.imul(h,31)+buf[i]+3*buf[i+1]+7*buf[i+2])|0;
    if(hash!==null&&h!==hash)changes++;hash=h
   }catch{}
  }
  const v=videoLayer.querySelector('video');
  if(directReader?.active)directReader.rendered({epoch:received.epoch,sequence:received.sequence,frames,changes,
    fps:lastReport?(frames-lastFrames)*1000/(t-lastReport):0,renderMs:Math.max(0,t-received.at),
    visible:!document.hidden&&canvas.clientWidth>0&&canvas.clientHeight>0,gl:!gl.isContextLost(),micOff:micOff(),
    videoWarm:!!v&&v.readyState>=2&&!v.paused});
  lastReport=t;lastFrames=frames
 }
 function hide(){localVisible=false;localLayer.style.visibility='hidden';clearTimeout(framesTimer);framesTimer=null}
 function clear(){generation++;received=null;lastReport=lastFrames=lastSample=changes=0;hash=null;hide();renderer?.close();renderer=null;localLayer.replaceChildren();delete localLayer.dataset.frames;mode=null}
 function show(){if(!localVisible){localVisible=true;localLayer.style.visibility='visible'}onStatus('Kiosk music (local renderer)')}
 function waitForFrame(g){clearTimeout(framesTimer);framesTimer=setTimeout(()=>{if(stopped||g!==generation||!enabled())return;const n=Number(localLayer.dataset.frames);if(Number.isSafeInteger(n)&&n>0)show();else waitForFrame(g)},16)}
 async function register(){const r=await client.register([{key:'display-main',kind:'display'}]);displayId=r.sources?.find(x=>x.kind==='display'&&x.key==='display-main')?.sourceId;if(!displayId)throw Error('Display registration unavailable')}
 function markFresh(){last=now();clearTimeout(watchdog);watchdog=setTimeout(()=>{if(!stopped&&now()-last>=requestWatchdogMs-10)clear()},requestWatchdogMs)}
 const latestRequest=async(meta)=>{let direct=null;try{direct=await directReader?.next(meta)}catch{}return direct??(await client.requestBinary(meta)).meta};
 async function step(){if(stopped||reading)return;reading=true;let delay=0;try{
 if(!enabled()){directReader?.pause?.();clear();delay=retryMs;return}if(!displayId)await register();directReader?.connect?.(displayId);
 const r=await latestRequest({type:KIOSK_DATA_TYPE,sourceId:displayId,epoch,after:sequence});
 if(stopped||!enabled()){clear();return}
 if(!validDataPacket(r,displayId))throw Error('Kiosk data unavailable');markFresh();
 if(epoch!==r.epoch){epoch=r.epoch;sequence=-1;clear()}
 if(r.sequence<sequence||(r.sequence===sequence&&(renderer||r.renderer!==MUSIC_RENDERER)))return;sequence=r.sequence;
 if(r.renderer!==MUSIC_RENDERER||!r.data){clear();return}
 if(!renderer){clear();mode=r.mode;const g=generation;const factory=await loadRenderer();if(stopped||g!==generation||!enabled())return;
 const result=await factory(localLayer,{onFrame});if(stopped||g!==generation||!enabled()){result.close();return}renderer=result;
 // A slow module/GL initialization must not reveal yesterday's mode. Read
 // the current latest packet before revealing the first actual local frame.
 const latest=await latestRequest({type:KIOSK_DATA_TYPE,sourceId:displayId,epoch:null,after:-1});
 if(stopped||g!==generation||!enabled()||!validDataPacket(latest,displayId)||latest.epoch!==epoch||latest.renderer!==MUSIC_RENDERER||!latest.data){clear();return}
 sequence=latest.sequence;markFresh();take(latest);waitForFrame(g);return}
 take(r);
 }catch(e){clear();displayId=null;epoch=null;sequence=-1;delay=retryMs}
 finally{reading=false;if(!stopped)timer=setTimeout(step,delay)}}
 void step();return {close(){if(stopped)return;stopped=true;clearTimeout(timer);clearTimeout(watchdog);clear();stream.close();directReader?.close?.();videoLayer.remove();localLayer.remove();delete surface.dataset.kioskHybrid}};
}


