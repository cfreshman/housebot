// Adapter for the existing encrypted, paired sensor RPC lane. The owner
// provider supplies resolveSensor, which uses its current grant registry
// and exact camera source ownership. No independent enrollment or listener.
export function createSensorLightExchange({controller,resolveSensor,now=Date.now,requestTimeoutMs=20000,freshMs=3500}){
 const peers=new Map();
 const fail=(record)=>{const job=record.job;record.job=null;if(job){clearTimeout(job.timer);job.resolve({accepted:null})}};
 function read(record){
  return {available:record.online&&now()-record.at<=freshMs,state:{power:record.power},reportedAtMs:record.at}
 }
 function write(record,state,{actionId}){
  if(!read(record).available||record.job)return {accepted:false};
  return new Promise(resolve=>{const job={actionId,epoch:record.epoch,sourceId:record.sourceId,power:state.power,resolve,delivered:false};job.timer=setTimeout(()=>{if(record.job===job)fail(record)},requestTimeoutMs);job.timer.unref?.();record.job=job})
 }
 async function exchange(input,ctx){
  const identity=await resolveSensor(ctx,input.sourceId);
  if(!identity||typeof identity.deviceId!=='string'||typeof input.epoch!=='string'||!input.epoch||typeof input.available!=='boolean'||!['boolean','object'].includes(typeof input.power)||input.power!==null&&typeof input.power!=='boolean')throw Error('Paired sensor capability unavailable');
  let r=peers.get(identity.deviceId);
  if(!r&&!input.available)return {accepted:true,command:null};
  if(!r){
   r={id:identity.deviceId+'/light-torch',epoch:input.epoch,sourceId:input.sourceId,online:true,at:now(),power:input.power,job:null};peers.set(identity.deviceId,r);
   controller.register({id:r.id,deviceId:identity.deviceId,provider:'paired-browser-torch',kind:'light',label:identity.label+' torch',capability:{power:true},location:null,adapter:{read:()=>read(r),write:(state,meta)=>write(r,state,meta)}});
  }
  if((r.epoch!==input.epoch||r.sourceId!==input.sourceId)&&r.job)fail(r);
  r.epoch=input.epoch;r.sourceId=input.sourceId;r.online=input.available;r.at=now();r.power=input.available?input.power:null;
  if(!input.available){fail(r);return {accepted:true,command:null}}
  const job=r.job;
  if(job&&input.receipt?.actionId===job.actionId&&input.receipt?.epoch===job.epoch&&job.delivered){
   clearTimeout(job.timer);r.job=null;
   job.resolve({accepted:input.receipt.accepted===true?true:input.receipt.accepted===false?false:null,receiptId:job.actionId});
  }
  if(r.job&&!r.job.delivered){
   r.job.delivered=true;return {accepted:true,command:{actionId:r.job.actionId,epoch:r.job.epoch,sourceId:r.job.sourceId,power:r.job.power}}
  }
  return {accepted:true,command:null}
 }
 return {exchange}
}
// Called from the existing sensor heartbeat with the actual selected camera
// track identity, its registered source id and the capture epoch.
export function createTorchExchangeClient({request,adapter,getSource}){
 let receipt=null,busy=false;
 return async function sync(){
  if(busy)return;const source=getSource();if(!source)return;busy=true;
  try{
   const state=adapter.read(),sent=receipt;
   const r=await request('lights.sensor.exchange',{sourceId:source.sourceId,epoch:source.epoch,available:state.available,power:state.state.power,...(sent?{receipt:sent}:{})});
   if(receipt===sent)receipt=null;
   const command=r?.command,current=getSource();
   if(!command)return;
   let accepted=null;
   if(current?.sourceId===command.sourceId&&current.epoch===command.epoch){try{accepted=(await adapter.write({power:command.power})).accepted}catch{}}
   receipt={actionId:command.actionId,epoch:command.epoch,accepted};
  }finally{busy=false}
 }
}
