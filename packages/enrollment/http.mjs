import {identity} from '../wire/identity.mjs'
export async function record(value,key="housebotDevice") {
 const db=await new Promise((ok,no)=>{
   const open=indexedDB.open('housebot-enrollment',1)
   open.onupgradeneeded=()=>open.result.createObjectStore('owner')
   open.onerror=()=>no(open.error);open.onsuccess=()=>ok(open.result)
 })
 try{
   return await new Promise((ok,no)=>{
     const tx=db.transaction('owner',value?'readwrite':'readonly')
     const s=tx.objectStore('owner'),r=value?s.put(value,key):s.get(key)
     tx.oncomplete=()=>ok(r.result);tx.onabort=()=>no(tx.error)
   })
 }finally{db.close()}
}
let self
export async function post(path,data){
 const r=await fetch(path,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(data),cache:'no-store',redirect:'error'})
 if(!r.ok)throw Error('Request unavailable. Check this home and pairing.')
 return r.json()
}
export function request(op,input,harness){
 const auth=self?{viewerId:self.viewerId,credential:self.credential}:null
 return post('/api/owner',{auth,op,input,app:harness?'harness':'housebot'})
}
export async function session(harness){
 const info=await post('/api/info',{})
 if(info.preview)return info
 const grant=new URLSearchParams(location.hash.slice(1)).get('pair')
 if(grant){
   history.replaceState(null,'',location.pathname)
   const keys=await identity()
   const paired=await post('/api/admit',{type:'pair',grant,pk:keys.pk})
   await record({...keys,...paired})
 }
 self=await record()
 if(!self){
   const main=document.querySelector('main')
   main.innerHTML='<div class="blank"><h1>Pair this browser</h1><p>Scan the home setup QR with your phone camera. The link opens this home and pairs this browser.</p><a class="button" href="/device/">Use this browser as a device</a></div>'
   return null
 }
 return {...info,viewerId:self.viewerId}
}
