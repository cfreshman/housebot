import {createKioskDataFanout,watchPresentationFile} from './kiosk-data-fanout.mjs'
import {createOwnerDirectKioskControl,DIRECT_KIOSK_TYPES} from './owner-direct-kiosk-control.mjs'
import {createOwnerLocalKioskData} from './owner-local-kiosk-data.mjs'
import {writeFile,rename} from 'node:fs/promises'
import {join} from 'node:path'

// Reuse the existing authenticated sensor dispatch. Registration and pairing
// are checked before each subscription and periodically for the direct path.
export function attachKioskTransport({control,authorizeDisplay,receipt,state,featureStream,watchPresentation,observe}){
 const latest=new Map(),recent=[],byDisplay=new Map()
 let dirty=false,writing=false,closed=false
 function report(row){
  if(closed)return
  observe?.(row)
  latest.set(row.sourceId,row);dirty=true
  if(row.phase==='rendered'){
   const log=byDisplay.get(row.sourceId)||[];log.push(row);if(log.length>120)log.shift();byDisplay.set(row.sourceId,log)
  }else{recent.push(row);if(recent.length>40)recent.shift()}
 }
 const flush=async()=>{
  if(!dirty||writing||closed||!state)return
  dirty=false;writing=true
  const file=join(state,'kiosk-local-render.json'),tmp=file+'.'+process.pid+'.tmp'
  try{await writeFile(tmp,JSON.stringify({at:Date.now(),displays:[...latest.values()],recent,observations:Object.fromEntries(byDisplay)}));await rename(tmp,file)}
  catch{dirty=true}finally{writing=false}
 }
 const timer=setInterval(flush,1000);timer.unref?.()
 const fanout=createKioskDataFanout({authorizeDisplay,featureStream,watchPresentation:watchPresentation||((fn)=>watchPresentationFile(receipt,fn))})
 const peer=createOwnerLocalKioskData({report})
 const direct=createOwnerDirectKioskControl({authorizeDisplay,fanout,peer})
 const handles=w=>DIRECT_KIOSK_TYPES.has(w.meta?.type)||fanout.handles(w)||!!control?.handles(w)
 async function submit(w){
  if(fanout.handles(w))return fanout.submit(w)
  if(!DIRECT_KIOSK_TYPES.has(w.meta?.type))return control.submit(w)
  try{return await direct.execute(w.viewerId,w.meta,w.body)}
  catch(e){
   if(w.meta?.type==='data-direct-open'&&/^browser-[a-f0-9]{24}$/.test(w.meta?.sourceId||''))report({at:Date.now(),sourceId:w.meta.sourceId,phase:'unavailable'})
   throw e
  }
 }
 async function close(){if(closed)return;closed=true;clearInterval(timer);await Promise.allSettled([direct.close(),control?.close()]);peer.clear();fanout.close()}
 return {handles,submit,close}
}

