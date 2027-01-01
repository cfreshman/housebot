// Only pairing, cloud RPC, archive receipts, and the input track are generated.
// Sensor app, controls, browser producers, service worker, signaling handlers,
// background renderer, named pipe, and shared graph are the real candidate code.
import {readFileSync,existsSync} from 'node:fs';
import {basename,join} from 'node:path';
const mocks={
 'connect.mjs':'export async function scopedConnection(){return {}}',
 'housebot-rpc.mjs':'export function createClient(){return {async connect(){},close(){},async request(){return {}}}}',
 'sensor-client.mjs': 'export function createSensorClient(){return window.fixtureClient}'
};
export function serveSurface(req,res,dir){
 const path=new URL(req.url,'http://localhost').pathname;
 if(!/^\/housebot\/(?:sensor\/[\w.-]*|housebot-rpc\.mjs)$/.test(path)){res.writeHead(404);return res.end()}
 const name=path.endsWith('/')?'index.html':basename(path);
 const file=existsSync(join(dir,'sensor-v19/public',name))?join(dir,'sensor-v19/public',name):existsSync(join(dir,'public',name))?join(dir,'public',name):join(dir,'site',path);
 const type=name.endsWith('html')?'text/html':name.endsWith('.css')?'text/css':name.endsWith('webmanifest')?'application/manifest+json':'text/javascript';
 if(!mocks[name]&&!existsSync(file)){console.log('unserved',name);res.writeHead(404);return res.end()}
 res.writeHead(200,{'Content-Type':type,'Cache-Control':'no-store'});res.end(mocks[name]||readFileSync(file))
}
export async function initSurface(page,sourceId,rate,channels){
 await page.addInitScript(({sourceId,rate,channels})=>{
  // Observer only. Keep the exact sender, worklet and receiver modules.
  const send=RTCDataChannel.prototype.send;
  window.packetTimes=[];
  RTCDataChannel.prototype.send=function(x){
   if(this.label==='owner-mic-pcm-v1'&&x instanceof Uint8Array){
    const v=new DataView(x.buffer,x.byteOffset,x.byteLength);
    window.packetTimes.push([v.getUint32(8,true),performance.now(),this.bufferedAmount,x.byteLength,v.getUint8(28),v.getUint32(20,true),v.getFloat64(12,true)])
   }
   return send.call(this,x)
  };
  const Audio=window.AudioContext;
  window.AudioContext=class extends Audio{
   constructor(options={}){super({...options,sampleRate:rate})}
   createMediaStreamSource(stream){
    // Provide exactly N equal generated source channels before both
    // unchanged capture consumers. The MediaStream roundtrip alone
    // yielded two channels on this Chromium even with a mono destination.
    const source=super.createMediaStreamSource(stream),split=this.createChannelSplitter(2),merge=this.createChannelMerger(channels);
    source.connect(split);for(let i=0;i<channels;i++)split.connect(merge,0,i);
    return merge
   }
  };
  window.noMediaYet=true;window.acks=0;
  navigator.mediaDevices.getUserMedia=async opts=>{
   if(!opts.audio||opts.video)throw Error('Generated microphone only');
   window.noMediaYet=false;
   const ctx=new AudioContext();await ctx.resume();
   const osc=ctx.createOscillator(),gain=ctx.createGain(),dest=ctx.createMediaStreamDestination();dest.channelCount=2;
   osc.frequency.value=920;gain.gain.value=0;osc.connect(gain).connect(dest);osc.start();
   const track=dest.stream.getAudioTracks()[0];
   window.pulse=()=>{const t=Date.now();gain.gain.setValueAtTime(.15,ctx.currentTime);gain.gain.setValueAtTime(0,ctx.currentTime+.23);return t};
   window.finish=()=>track.readyState==='live';
   return dest.stream
  };
  window.fixtureClient={
   async connect(){},close(){},async diagnostic(){},async kioskSnapshot(){return {}},
   async register(caps){return {ok:true,type:'registered',sources:caps.map(c=>({key:c.key,kind:c.kind,sourceId}))}},
   async sendSampleOrdered(m,bytes){
    if(m.sourceId!==sourceId||bytes.byteLength!==m.sampleCount*m.channels*4)throw Error('Bad generated sample envelope');
    if(window.failOneArchiveAck){window.failOneArchiveAck=false;window.failureTime=Date.now();throw Error('Fixture transport failure')}
    if(window.epochSeen!==m.epoch){
     await fixtureEpoch(m.epoch);
     window.epochSeen=m.epoch;
     if(window.failureTime)window.recoveredTime=Date.now()
    }
    window.acks++;
    return {ok:true,type:'sample-receipt',sourceId,epoch:m.epoch,sequence:m.sequence,receivedAt:new Date().toISOString(),duplicate:false}
   },
   async requestBinary(m){return {meta:m.type.startsWith('audio-')?await fixtureSignal(m):{ok:false}}}
  }
 },{sourceId,rate,channels})
}
export async function startSurface(page){
 await page.waitForFunction(()=>document.querySelector('#sensor button')!==null,null,{timeout:10000});
 await page.evaluate(()=>navigator.serviceWorker.ready.then(()=>true));
 await page.waitForTimeout(350);
 console.log('first use',await page.evaluate(()=>[window.noMediaYet,[...document.querySelectorAll('button')].filter(x=>x.offsetWidth>0).map(x=>x.textContent)]));
 const microphone=page.getByRole('button',{name:'Start microphone check',exact:true});
 if(!await microphone.isVisible()){
   if(!await page.locator('#settingsToggle').isVisible())await page.locator('#overlayTap').click({timeout:4000});await page.locator('#settingsToggle').click({timeout:4000})
 }
 await microphone.click({timeout:4500});
 await page.waitForFunction(()=>window.noMediaYet===false);
 await page.getByRole('button',{name:'Share active sensors',exact:true}).click({timeout:4500});
 await page.waitForFunction(()=>window.acks>0,null,{timeout:7000});
 console.log('archive receipts started',await page.evaluate(()=>window.acks));
 return true
}



