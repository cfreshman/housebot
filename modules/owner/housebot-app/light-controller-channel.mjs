// Reuse one authenticated local controller connection for the ongoing sensor
// heartbeat. Opening a CLI subprocess per polling camera would add CPU load.
export function createLightControllerChannel(withController){
 let active=null,closed=false;
 function open(){
  if(closed)return Promise.reject(Error('Sensor controller closed'));
  if(active)return active.ready;
  let readyResolve,readyReject,release;
  const entry={ready:new Promise((res,rej)=>{readyResolve=res;readyReject=rej}),done:new Promise(res=>{release=res}),release};
  active=entry;
  Promise.resolve().then(()=>withController(async call=>{if(closed||active!==entry){readyReject(Error('Sensor controller closed'));return}readyResolve(call);await entry.done},{owner:true})).catch(e=>readyReject(e)).finally(()=>{if(active===entry)active=null});
  return entry.ready;
 }
 async function request(input){const pending=open(),entry=active;try{const call=await pending;if(closed)throw Error('Sensor controller closed');return await call('housebot_light_sensor_exchange',input)}catch(e){if(entry&&active===entry){active=null;entry.release()}throw e}}
 return {request,close(){closed=true;active?.release();active=null}};
}
