import {openRpc,sealRpc} from './housebot-rpc.mjs'
// No new local listener. A separate owner-local publisher uses the existing paired ticket.
export async function startHousebotPublisher({url,ticket,keys,provide,admit=async()=>null,viewerKeys=async()=>null,WebSocketImpl=globalThis.WebSocket,onState=()=>{}}){
 const t=await ticket();const ws=new WebSocketImpl(url)
 let chain=Promise.resolve(),seen=new Set()
 const closed=new Promise(resolve=>ws.addEventListener('close',()=>{onState('offline');resolve()}))
 ws.addEventListener('error',()=>ws.close())
 ws.addEventListener('message',ev=>{
  chain=chain.then(async()=>{
   const m=JSON.parse(ev.data)
   if(m.type==='ready'){onState('connected');return}
   if(m.type==='admit'){const answer=async()=>{let a;try{a=await admit(m.input)}catch{};if(ws.readyState===1)ws.send(JSON.stringify({type:'admission',id:m.id,ok:!!a,...(a?{viewerId:a.viewerId,desk:a.desk,...(a.credential?{credential:a.credential}:{})}:{})}));};
    // A displayed sensor waits for an owner RPC on this same socket.
    if(m.input?.flow==='display-v1')void answer().catch(()=>{});else await answer();return}
   if(m.type!=='request'||seen.has(m.id))return
   seen.add(m.id);if(seen.size>256)seen.delete(seen.values().next().value)
   const reader=m.viewerId?await viewerKeys(m.viewerId):keys;if(!reader)return
   let request;try{request=await openRpc(reader,m.id,'request',m.box,'phone')}catch{return}
   const reply=async()=>{let result;try{result={ok:true,data:await provide(request,{reader,viewerId:m.viewerId,active:()=>ws.readyState===1,requestEnvelope:{id:m.id,viewerId:m.viewerId,box:m.box}})}}catch{result={ok:false,error:'Housebot request unavailable'}}
   if(ws.readyState!==1)return
   try{const box=await sealRpc(reader,m.id,'response',result);if(ws.readyState===1)ws.send(JSON.stringify({type:'response',id:m.id,box}))}
   catch{const box=await sealRpc(reader,m.id,'response',{ok:false,error:'Response exceeds transport size'});if(ws.readyState===1)ws.send(JSON.stringify({type:'response',id:m.id,box}))}}
   if(['owner.cutout.preview','owner.shared.read','owner.shared.inventory','camera.stream.pull','intercom.owner.pcm.pull','archive.timeline','archive.window.open','archive.window.chunk','archive.window.close','archive.sources','intercom.owner.calls.audio','intercom.owner.calls.list'].includes(request.op))void reply().catch(()=>ws.close());else await reply()
  }).catch(()=>ws.close())
 })
 await new Promise((resolve,reject)=>{const timer=setTimeout(()=>{ws.close();reject(Error('Publisher timeout'))},5000);ws.addEventListener('open',()=>{clearTimeout(timer);ws.send(JSON.stringify({type:'auth',ticket:t.ticket}));resolve()});ws.addEventListener('error',()=>{clearTimeout(timer);reject(Error('Publisher unavailable'))})})
 return {close:()=>ws.close(),closed}
}


