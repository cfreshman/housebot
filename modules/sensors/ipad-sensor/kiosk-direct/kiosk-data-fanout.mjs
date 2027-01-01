import {randomUUID} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {watch} from 'node:fs';
import {basename,dirname} from 'node:path';
import {KIOSK_DATA_TYPE,MODES,cleanMusicFeatures,cleanPresentation} from './kiosk-data-contract.mjs';
// One upstream connection, irrespective of subscriber count. Only default SSE
// numeric feature events are forwarded; "media" events and arbitrary fields are not.
export async function readFeatureStream(onFeature,signal,{fetchImpl=fetch,origin='http://127.0.0.1:18772'}={}){
 const r=await fetchImpl(origin+'/api/features',{headers:{Accept:'text/event-stream'},cache:'no-store',redirect:'error',signal});
 if(!r.ok||!String(r.headers.get('content-type')||'').startsWith('text/event-stream')||!r.body)throw Error('Kiosk numeric source unavailable');
 const reader=r.body.getReader(),decoder=new TextDecoder();let pending='',event='',data=[];
 try{while(!signal.aborted){const {done,value}=await reader.read();if(done)break;pending+=decoder.decode(value,{stream:true});if(pending.length>65536)throw Error('Kiosk feature event too large');
 let nl;while((nl=pending.indexOf('\n'))!==-1){let line=pending.slice(0,nl).replace(/\r$/,'');pending=pending.slice(nl+1);
 if(!line){if((!event||event==='message')&&data.length)try{const f=cleanMusicFeatures(JSON.parse(data.join('\n')));if(f)onFeature(f)}catch{}event='';data=[];continue}
 if(line.startsWith('event:'))event=line.slice(6).trim();else if(line.startsWith('data:')&&(!event||event==='message')){data.push(line.slice(5).trim());if(data.reduce((n,v)=>n+v.length,0)>4096)throw Error('Feature packet too large')}
 }}}finally{try{await reader.cancel()}catch{}reader.releaseLock()}
}
export function watchPresentationFile(filename,onPresentation,{clock=Date.now}={}){
 let disposed=false,busy=false,again=false;
 async function sample(){if(disposed)return;if(busy){again=true;return}busy=true;try{let p=null;try{p=JSON.parse(await readFile(filename,'utf8'))}catch{}if(!disposed)onPresentation(p)}finally{busy=false;if(again){again=false;void sample()}}}
 let w;try{w=watch(dirname(filename),(event,name)=>{if(!name||String(name)===basename(filename))void sample()});w.on('error',()=>{})}catch{}
 // Re-read only the small local receipt if watch events go missing on rename.
 const timer=setInterval(sample,1000);timer.unref?.();void sample();return ()=>{disposed=true;clearInterval(timer);w?.close()}
}
export function createKioskDataFanout({authorizeDisplay,featureStream=readFeatureStream,watchPresentation,clock=Date.now,waitMs=350,idleMs=3000}){
 let epoch=randomUUID(),sequence=0,presentation=null,music=null,musicAt=0,signature='',frame={mode:'unknown',renderer:null,data:null,observedAt:clock()},abort=null,stopWatch=null,loop=null,idle=null,lastRequest=0,closed=false,active=0;
 const waiters=new Set(),pendingViewers=new Set(),direct=new Set();
 const packet=sourceId=>({ok:true,type:KIOSK_DATA_TYPE,sourceId,epoch,sequence,...frame,serverNow:clock()});
 function publish(){const p=cleanPresentation(presentation,clock()),registry=MODES[p.mode],fresh=music&&clock()-musicAt<2000;
 const data=registry.renderer&&fresh?music:null,renderer=data?registry.renderer:null;
 const sig=JSON.stringify([p.mode,renderer,data]);
 if(sig===signature)return;signature=sig;frame={mode:p.mode,renderer,data,observedAt:clock()};sequence++;
 for(const notify of [...waiters])notify();
 for(const d of [...direct])try{d.send(packet(d.sourceId))}catch{d.close()}
 }
 function feature(f){music=cleanMusicFeatures(f);musicAt=clock();publish()}
 function start(){if(closed||abort)return;const controller=abort=new AbortController();
 stopWatch=watchPresentation?.(p=>{presentation=p;publish()})??null;
 loop=(async()=>{while(!controller.signal.aborted){try{await featureStream(f=>{if(abort===controller&&!controller.signal.aborted)feature(f)},controller.signal)}catch{}if(controller.signal.aborted)break;if(abort===controller)feature(null);await new Promise(r=>setTimeout(r,300))}})();
 idle=setInterval(()=>{publish();if(!active&&!direct.size&&clock()-lastRequest>=idleMs)stop()},200);idle.unref?.();
 }
 function stop(){abort?.abort();abort=null;stopWatch?.();stopWatch=null;if(idle)clearInterval(idle);idle=null;music=null;musicAt=0;presentation=null;publish()}
 function handles(w){return w.meta?.type===KIOSK_DATA_TYPE}
 async function submit({viewerId,meta,body}){if(closed||body?.length||typeof meta?.sourceId!=='string'||!await authorizeDisplay(viewerId,meta.sourceId))return {ok:false,error:'Display not registered by this paired viewer'};
 const key=viewerId+'\u0000'+meta.sourceId;if(pendingViewers.has(key))return {ok:false,error:'Kiosk latest-state request already pending'};
 pendingViewers.add(key);active++;lastRequest=clock();try{start();publish();if(meta.epoch===epoch&&meta.after===sequence)await new Promise(resolve=>{let timer;const notify=()=>{clearTimeout(timer);waiters.delete(notify);resolve()};waiters.add(notify);timer=setTimeout(notify,waitMs)});
 publish();if(closed||!await authorizeDisplay(viewerId,meta.sourceId))return {ok:false,error:'Display not registered by this paired viewer'};
 return packet(meta.sourceId);
 }finally{active--;pendingViewers.delete(key);lastRequest=clock()}}
 // Direct transport receives the same latest state from the one upstream.
 async function subscribeDirect({viewerId,sourceId,send}){if(closed||!await authorizeDisplay(viewerId,sourceId)||typeof send!=='function')throw Error('Display not registered by this paired viewer');
 const d={viewerId,sourceId,send,close(){direct.delete(d);lastRequest=clock()}};direct.add(d);start();publish();d.send(packet(sourceId));return {latest:()=>packet(sourceId),close:d.close}}
 return {handles,submit,subscribeDirect,close(){closed=true;for(const d of [...direct])d.close();stop();for(const notify of [...waiters])notify()}};
}

