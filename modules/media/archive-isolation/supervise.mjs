// The paired publisher owns the WebSocket and controls. Only replace the
// failed child. Retry an interrupted immutable sample once with the exact
// original identity; never reissue arbitrary device actions.
export function localIngest(options){
 const {state}=options
 let current=null,stopped=false,restart=null,finish,attempt=0,errors=0,phase='starting',lastFailure=null
 const closed=new Promise(resolve=>finish=resolve)
 let publishing=Promise.resolve()
 function status(next,reason){
  phase=next
  if(reason){errors++;lastFailure={at:Date.now(),reason}}
  const dest=join(state,'browser-ingest-worker-health.json'),tmp=dest+'.'+process.pid+'.tmp'
  const msg=JSON.stringify({at:Date.now(),pid:process.pid,phase,attempt,errors,lastFailure})
  publishing=publishing.then(()=>writeFile(tmp,msg)).then(()=>rename(tmp,dest)).catch(()=>{})
 }
 function start(){
  if(stopped)throw Error('Sensor ingestion closed')
  if(current)return current
  clearTimeout(restart);restart=null;attempt++
  const worker=startArchiveWorker(options)
  current=worker;status('starting')
  worker.closed.then(()=>{
   if(stopped||current!==worker)return
   current=null;status('restarting',worker.reason())
   // Wait for a new operation or automatically replay the durable backlog.
   restart=setTimeout(()=>{if(!stopped&&!current)start()},1000)
   restart.unref?.()
  })
  return worker
 }
 async function execute(viewerId,meta,body){
  const worker=start()
  let reply
  try{reply=await worker.execute(viewerId,meta,body)}
  catch(e){
   if(stopped||!worker.failed()||meta?.type!=='sample')throw e
   if(current===worker){
    current=null;status('restarting',worker.reason())
   }
   reply=await start().execute(viewerId,meta,body)
  }
  if(phase!=='ready'&&!stopped)status('ready')
  return reply
 }
 function close(){
  if(stopped)return
  stopped=true;clearTimeout(restart);current?.close();current=null
  status('closed');finish()
 }
 start();return {execute,closed,close}
}
