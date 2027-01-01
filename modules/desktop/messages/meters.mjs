const time=()=>Date.now()
export function phoneMeters({keys,device,api,owner}){
 const streams=new Map()
 let latest=0
 const clock=()=>latest=Math.max(latest+1,time())
 async function publish(kind,ref,content,forDevice=device(),stamp=clock()){
   if(kind==='reading'||!owner(forDevice))return
   const k=keys()
   const packet=await k.seal({kind:'meter',body:'Display',ref,group:kind,content,stamp})
   if(!owner(forDevice)||k!==keys())return
   const receipt=await api('meter-write',{kind,ref,packet,stamp},AbortSignal.timeout(8500))
   if(receipt.stored&&owner(forDevice)){
     // Speed up an already open tab. Reconnect and missed events use the
     // durable encrypted reading with the same packet ID.
     void api('live',packet,AbortSignal.timeout(4500)).catch(()=>{})
   }
   return receipt
 }
 // Retired message score experiment. Keep compatibility with existing desktop
 // callers and old queued requests, but never run a scoring model or write a score.
 async function measure(){return undefined}
 async function ratePhotos(){return undefined}
 async function response(){return undefined}
 async function status(){
   const reader=keys(),result=await api('meter-state')
   const rows=await Promise.all(result.rows.map(async ({reading,...row})=>{
     if(!reading||reader!==keys())return row
     const item=await reader.open(JSON.parse(reading)).catch(()=>null)
     if(item?.kind!=='meter'||item.ref!==row.ref)return row
     const {model,ratings,author,highlights,photos}=item.content
     return {...row,model,author,photos,...(author?{cool:ratings?.[0]?.[0],highlightSelection:!!highlights}:{})}
   }))
   return {rows:reader===keys()?rows:[]}
 }
 async function activity(ref,label,phase,summary,forDevice=device(),member=false,agentKey,count,recipientStatus){
   if(!ref||!owner(forDevice))return
   const members=streams.get(ref)||new Map(),at=clock()
   const closed=['idle','withdrawn'].includes(phase)
   const routing=phase==='multiple'||phase==='recipient'
   const key=phase==='multiple'?'route:multiple':phase==='recipient'?'route:recipient:'+agentKey:'activity:'+(agentKey||label)
   for(const [k,v] of members)if(at-v.at>=120000)members.delete(k)
   const existing=[...members].find(([k,v])=>!k.startsWith('route:')&&(agentKey&&v.agentKey?agentKey===v.agentKey:label===v.label))
   const liveKey=existing?.[0]||key
   const streamKey=routing?key:liveKey
   const lines=closed||routing?[]:members.get(streamKey)?.lines.slice(-4)||[]
   if(!closed&&summary&&lines.at(-1)!==summary)lines.push(summary)
   const row={label,phase,lines,at,member,agentKey,count,recipientStatus}
   if(closed&&!member&&!members.has('route:multiple'))members.clear()
   else if(closed)members.delete(liveKey)
   else {members.delete(streamKey);members.set(streamKey,row)}
   // Routing metadata is separate from actual activity. Keep the existing
   // live-stream bound without dropping explicit recipient identities.
   const live=[...members.keys()].filter(k=>!k.startsWith('route:'))
   while(live.length>5)members.delete(live.shift())
   if(!members.size)streams.delete(ref)
   else streams.set(ref,members)
   if(streams.size>30)streams.delete(streams.keys().next().value)
   const snapshot={...row,others:[...members].filter(([k])=>k!==streamKey).map(([,v])=>v)}
   // Fit the authenticated envelope even when all summaries contain emoji.
   while(Buffer.byteLength(JSON.stringify(snapshot))>9700){
     const longest=[snapshot,...snapshot.others].sort((a,b)=>b.lines.length-a.lines.length)[0]
     if(longest.lines.length<=1)break
     longest.lines=longest.lines.slice(1)
   }
   return publish('activity',ref,snapshot,forDevice,row.at)
 }
 return {measure,response,ratePhotos,activity,publish,status,reset(){streams.clear()}}
}
