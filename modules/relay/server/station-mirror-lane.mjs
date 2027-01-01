import {createRequire} from 'node:module'
const path='/realtime/v1?lane=station'
const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/
const encoded=/^[A-Za-z0-9_-]+$/
export function stationMirrorLane({authorize,paired,currentOwner,allowedOrigins,now=Date.now,WebSocketServerImpl}){
 const wss=new (WebSocketServerImpl??createRequire(import.meta.url)('ws').WebSocketServer)({noServer:true,maxPayload:1024*1024,perMessageDeflate:false})
 let publisher=null;const viewers=new Set(),sessions=new Set()
 const send=(s,m)=>{if(!s||s.ws.readyState!==1||s.ws.bufferedAmount>128000)return false;s.ws.send(JSON.stringify(m));return true}
 async function active(s,role){if(!s?.auth||s.auth.role!==role||s.auth.scope==='speech'||s.auth.expires<=now())return false
  const a=await paired(s.auth.token,s.auth.device);return a?.role===role&&a.device===s.auth.device&&await currentOwner()===s.auth.device&&s.ws.readyState===1}
 function demand(){if(publisher)send(publisher,{type:'demand',active:[...viewers].some(v=>v.auth?.device===publisher.auth?.device)})}
 function close(s){sessions.delete(s);viewers.delete(s);if(publisher===s)publisher=null;clearTimeout(s.timer);demand()}
 wss.on('connection',ws=>{
  const s={ws,auth:null,busy:false,alive:true};sessions.add(s)
  s.timer=setTimeout(()=>ws.close(1008),5000);s.timer.unref?.()
  ws.on('pong',()=>s.alive=true);ws.on('error',()=>{});ws.on('close',()=>close(s))
  ws.on('message',async(raw,binary)=>{
   if(binary)return ws.close(1008)
   let m;try{m=JSON.parse(raw.toString())}catch{return ws.close(1007)}
   if(s.busy)return // no queued stale work; authentication or frame operation is in progress
   s.busy=true
   try{
    if(!s.auth){
     if(m?.type!=='auth'||typeof m.ticket!=='string'||m.ticket.length>256)return ws.close(1008)
     const auth=await authorize(m.ticket);if(!auth||!['pc','phone'].includes(auth.role)||auth.scope==='speech')return ws.close(1008)
     s.auth=auth
     if(!await active(s,auth.role))return ws.close(1008)
     clearTimeout(s.timer);s.timer=setTimeout(()=>ws.close(1008),Math.min(600000,auth.expires-now()));s.timer.unref?.()
     if(auth.role==='pc'){const old=publisher;publisher=s;if(old&&old!==s)old.ws.close(1008)}
     else viewers.add(s)
     send(s,{type:'ready'});demand();return
    }
    if(s.auth.role!=='pc'||publisher!==s||m?.type!=='frame'||!uuid.test(m.id||'')||!Number.isSafeInteger(m.at)||Math.abs(now()-m.at)>5000||typeof m.box!=='string'||m.box.length>900000||!encoded.test(m.box))return ws.close(1008)
    if(!await active(s,'pc'))return ws.close(1008)
    for(const v of [...viewers]){
      if(v.auth.device!==s.auth.device||!await active(v,'phone')){v.ws.close(1008);continue}
      if(publisher===s&&viewers.has(v))send(v,{type:'frame',id:m.id,at:m.at,box:m.box})
    }
   }catch{ws.close(1011)}finally{s.busy=false}
  })
 })
 const interval=setInterval(()=>{for(const s of sessions){if(!s.alive){s.ws.terminate();continue}s.alive=false;s.ws.ping()}demand()},2000);interval.unref?.()
 return {upgrade(req,socket,head){if(req.url!==path)return false
   if((req.headers.origin&&!allowedOrigins.has(req.headers.origin))||sessions.size>=8){socket.end('HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n');return true}
   wss.handleUpgrade(req,socket,head,c=>wss.emit('connection',c));return true},close(){clearInterval(interval);for(const s of sessions)s.ws.terminate();wss.close()}}
}
