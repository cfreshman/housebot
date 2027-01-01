import {mountGuestIntercom} from './intercom-guest-console.candidate.mjs';
const root=document.querySelector('#call'),callId=root?.dataset.callId,kind=root?.dataset.kind;
const b64=b=>btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
async function req(endpoint,data){const r=await fetch('/v1/housebot-guest/'+endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),credentials:'same-origin',cache:'no-store',referrerPolicy:'no-referrer'});const j=await r.json();if(!r.ok||!j.ok)throw Error('Call unavailable');return j.result}
async function activeDevice(){const db=await new Promise((resolve,reject)=>{const r=indexedDB.open('housebot-guest-keys-v1',1);r.onupgradeneeded=()=>r.result.createObjectStore('keys');r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)});try{return await new Promise((resolve,reject)=>{const tx=db.transaction('keys','readonly'),r=tx.objectStore('keys').get('active');tx.oncomplete=()=>resolve(r.result);tx.onerror=()=>reject(tx.error)})}finally{db.close()}}
let call=null;
try{
 if(!root||!/^[a-f0-9-]{36}$/.test(callId)||!['audio','video'].includes(kind)||!globalThis.LivekitClient?.Room)throw Error('Call unavailable');
 const device=await activeDevice();if(!device?.grantId||!device.privateKey||device.privateKey.extractable)throw Error('Guest proof unavailable');
 const signed=async body=>{const c=await req('real-intercom-challenge',{grantId:device.grantId,...body});const sig=await crypto.subtle.sign({name:'ECDSA',hash:'SHA-256'},device.privateKey,new TextEncoder().encode(c.signingText));return req('real-intercom-execute',{challengeId:c.challengeId,signature:b64(sig)})};
 const status=await signed({action:'status',callId});if(status.state!=='accepted'||status.id!==callId)throw Error('Call ended');
 call=await mountGuestIntercom({root,sdk:globalThis.LivekitClient,signed,kind,existingCallId:callId});
}catch{if(root){const p=document.createElement('p');p.textContent='Call unavailable. Return to your Guest invitation to request another call.';root.replaceChildren(p)}}
window.addEventListener('pagehide',()=>void call?.close(),{once:true});
