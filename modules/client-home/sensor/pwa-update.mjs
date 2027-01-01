export function installPwaUpdates({release,workerUrl,scope,beforeReload=()=>{},intervalMs=60000}){
 if(!('serviceWorker' in navigator))return {close(){}};
 let closed=false,registration=null,busy=false,reloading=false;
 const versionKey='hb-sensor-last-reload-release';
 async function versionOf(controller){
  if(!controller)return null;
  return new Promise(resolve=>{const channel=new MessageChannel(),timer=setTimeout(()=>{channel.port1.close();resolve(null)},1500);channel.port1.onmessage=e=>{clearTimeout(timer);channel.port1.close();resolve(typeof e.data?.version==='string'?e.data.version:null)};controller.postMessage({type:'release'},[channel.port2])});
 }
 async function changed(){
  if(closed||reloading)return;const version=await versionOf(navigator.serviceWorker.controller);if(!version||version===release)return;
  let prior=null;try{prior=sessionStorage.getItem(versionKey)}catch{}if(prior===version)return;
  reloading=true;try{sessionStorage.setItem(versionKey,version)}catch{}
  await beforeReload({type:'update',version});location.reload();
 }
 async function check(){if(closed||busy||!navigator.onLine)return;busy=true;try{registration??=await navigator.serviceWorker.register(workerUrl,{scope,updateViaCache:'none'});await registration.update();await changed()}catch{}finally{busy=false}}
 const visible=()=>{if(!document.hidden)void check()};
 navigator.serviceWorker.addEventListener('controllerchange',changed);window.addEventListener('online',check);document.addEventListener('visibilitychange',visible);
 const timer=setInterval(check,intervalMs);void check();
 return {close(){closed=true;clearInterval(timer);navigator.serviceWorker.removeEventListener('controllerchange',changed);window.removeEventListener('online',check);document.removeEventListener('visibilitychange',visible)}};
}
