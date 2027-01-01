// Reuse the existing public same-origin pinned LiveKit SDK and E2EE worker.
let promise;
export function loadLiveKitSourceSdk(){return promise??=new Promise((resolve,reject)=>{
 const s=document.createElement('script');s.src=new URL('/housebot/guest/intercom/livekit-client.umd.js',location.origin).href;
 s.onload=()=>globalThis.LivekitClient?.Room?resolve(globalThis.LivekitClient):reject(Error('LiveKit source SDK unavailable'));
 s.onerror=()=>{promise=null;reject(Error('LiveKit source SDK unavailable'))};document.head.append(s);
})}
export function createSourceE2EEWorker(){return new Worker(new URL('/housebot/guest/intercom/livekit-client.e2ee.worker.mjs',location.origin),{type:'module'})}
