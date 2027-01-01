export function wrapKioskRead(execute,{fetchImpl=fetch,origin='http://127.0.0.1:18776',onReceipt=()=>{},reloadBroker=null}={}){
 if(origin!=='http://127.0.0.1:18776')throw Error('Expected authoritative local Kiosk renderer');
 const displays=new Map();let lastAt=0,snapshot=null;
 const handle=async function(viewer,meta,body){
  if(meta.type==='register'){
   const r=await execute(viewer,meta,body);
   if(r.ok===true){let ids=displays.get(viewer);if(!ids)displays.set(viewer,ids=new Set());for(const d of r.sources||[])if(d.kind==='display')ids.add(d.sourceId)}
   return r;
  }
  if(!['kiosk-snapshot','kiosk-render-receipt','kiosk-reload-ack'].includes(meta.type))return execute(viewer,meta,body);
  if(body.length||!displays.get(viewer)?.has(meta.sourceId))return {ok:false,error:'Display not registered by this paired viewer'};
  if(meta.type==='kiosk-reload-ack'){if(!reloadBroker)return {ok:false,error:'Reload unavailable'};return reloadBroker.ack(meta.sourceId,meta.requestId,meta.phase)}
  if(meta.type==='kiosk-render-receipt'){if(!['music','2d','3d','sim','slide','foreground'].includes(meta.mode)||!['displayed','loaded','failed'].includes(meta.phase??(meta.mode==='music'?'displayed':null))||meta.mode==='music'&&(!Number.isSafeInteger(meta.frames)||meta.frames<1))return {ok:false,error:'Invalid render receipt'};onReceipt({sourceId:meta.sourceId,mode:meta.mode,token:meta.token??null,phase:meta.phase??'displayed',frames:meta.frames??null,receivedAt:Date.now(),basis:'browser-renderer-reported'});return {ok:true,type:'kiosk-render-ack'}}
  if(!snapshot||Date.now()-lastAt>300){
   const read=async path=>{const r=await fetchImpl(origin+path,{redirect:'error',signal:AbortSignal.timeout(2000)});if(!r.ok)throw Error('Kiosk source unavailable');return r.json()};
   const status=await read('/status'),mode=status?.mode;
   if(!['music','2d','3d','slide','sim','foreground'].includes(mode))return {ok:false,error:'Kiosk state unavailable'};
   let features=null;if(mode==='music'){
    const f=await read('/features');
    if(typeof f.playing!=='boolean'||!Array.isArray(f.bands)||f.bands.length!==6||f.bands.some(x=>!Number.isFinite(x)))return {ok:false,error:'Invalid Kiosk feature receipt'};
    features={playing:f.playing,bands:f.bands,visual:f.visual??null,source:typeof f.source==='string'?f.source:null};
   }
   snapshot={mode,features,token:typeof status.current?.token==='string'?status.current.token:null,observedAt:Date.now()};lastAt=Date.now();
  }
  return {ok:true,type:'kiosk-snapshot',sourceId:meta.sourceId,...snapshot,reload:await reloadBroker?.poll(meta.sourceId)??null};
 };handle.authorizeDisplay=(viewer,id)=>!!displays.get(viewer)?.has(id);return handle; }

