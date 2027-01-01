import {createServer} from 'node:http'
const path='/realtime/v1?lane=housebot'
const uuid=/^[a-f0-9-]{36}$/i,box=/^[A-Za-z0-9_-]+$/
const allowedBox=(m,max)=>uuid.test(m.id||'')&&typeof m.box==='string'&&m.box.length<=max&&m.box.length>=38&&box.test(m.box)
// Additive lane. Existing hub provides the very same one-use ticket and current pair check.
export function housebotLane({authorize,paired,currentOwner,allowedOrigins,WebSocketServerImpl,now=Date.now}){
 const wss=new WebSocketServerImpl({noServer:true,maxPayload:4300000,perMessageDeflate:false})
 const connections=new Set(),pending=new Map(),admissions=new Map();let provider=null
 const send=(s,m)=>{if(s?.ws.readyState!==1||s.ws.bufferedAmount>4500000)return false;s.ws.send(JSON.stringify(m));return true}
 async function active(s,role){const a=s?.auth;if(!a||a.role!==role||a.scope==='speech'||a.expires<=now()||s.ws.readyState!==1)return false
 if(a.scope==='housebot-app')return role==='phone'&&provider?.auth?.device===a.device&&await currentOwner()===a.device&&await active(provider,'pc')
 const p=await paired(a.token,a.device);return p?.role===role&&p.device===a.device&&await currentOwner()===a.device}
 function fail(id,reason){const job=pending.get(id);if(!job)return;pending.delete(id);clearTimeout(job.timer);send(job.viewer,{type:'unavailable',id,reason})}
 function cleanup(s){connections.delete(s);clearTimeout(s.timer);for(const [id,a] of admissions)if(a.viewer===s||a.publisher===s){clearTimeout(a.timer);admissions.delete(id);a.viewer.ws.close(1008)};if(provider===s){provider=null;for(const id of pending.keys())fail(id,'provider-offline')}else for(const [id,j] of pending)if(j.viewer===s){clearTimeout(j.timer);pending.delete(id)}}
 wss.on('connection',ws=>{
  const s={ws,auth:null,alive:true};let chain=Promise.resolve(),queued=0;connections.add(s);s.timer=setTimeout(()=>ws.close(1008),5000)
  ws.on('error',()=>{});ws.on('close',()=>cleanup(s));ws.on('pong',()=>s.alive=true)
  ws.on('message',(raw,binary)=>{
   if(binary||queued>=8)return ws.close(1008)
   queued++;chain=chain.then(async()=>{try{
    const m=JSON.parse(String(raw))
    if(!s.auth){
      if(['pair','resume'].includes(m.type)){
        if(s.admitting||raw.length>2048||!provider||!await active(provider,'pc')){ws.close(1008);return}
        s.admitting=true;const id=crypto.randomUUID(),publisher=provider;clearTimeout(s.timer);const timer=setTimeout(()=>{admissions.delete(id);ws.close(1008)},12000);admissions.set(id,{viewer:s,publisher,timer});
        if(!send(publisher,{type:'admit',id,input:m})){clearTimeout(timer);admissions.delete(id);ws.close(1008)};return
      }
      if(m.type!=='auth'||typeof m.ticket!=='string'||raw.length>1024)return ws.close(1008)
      const a=await authorize(m.ticket);if(!a||!['pc','phone'].includes(a.role))return ws.close(1008)
      s.auth=a;if(!await active(s,a.role))return ws.close(1008)
      clearTimeout(s.timer);s.timer=setTimeout(()=>ws.close(1008),Math.max(1,a.expires-now()))
      if(a.role==='pc'){const old=provider;provider=s;if(old&&old!==s){for(const id of pending.keys())fail(id,'provider-changed');old.ws.close(1008)}}
      send(s,{type:'ready'});return
    }
    if(s.auth.role==='pc'&&m.type==='admission'){
      if(s!==provider||!await active(s,'pc')||raw.length>2048)return ws.close(1008)
      const a=admissions.get(m.id);if(!a||a.publisher!==s)return;admissions.delete(m.id);clearTimeout(a.timer);const v=a.viewer;
      if(m.ok!==true||!uuid.test(m.viewerId||'')||typeof m.desk!=='string'||v.ws.readyState!==1){v.ws.close(1008);return}
      v.auth={role:'phone',scope:'housebot-app',device:s.auth.device,viewerId:m.viewerId,expires:now()+600000};v.timer=setTimeout(()=>v.ws.close(1008),600000);send(v,{type:'ready',viewerId:m.viewerId,desk:m.desk,...(m.credential?{credential:m.credential}:{})});return
    }
    if(s.auth.role==='phone'){
      if(m.type!=='request'||!allowedBox(m,32000)||pending.has(m.id)||!await active(s,'phone'))return ws.close(1008)
      if(pending.size>=8||[...pending.values()].some(j=>j.viewer===s)){send(s,{type:'unavailable',id:m.id,reason:'busy'});return}
      if(!provider||provider.auth.device!==s.auth.device||!await active(provider,'pc')){send(s,{type:'unavailable',id:m.id,reason:'provider-offline'});return}
      const job={viewer:s,provider,timer:setTimeout(()=>fail(m.id,'timeout'),18000)};pending.set(m.id,job)
      if(!send(provider,{type:'request',id:m.id,box:m.box,...(s.auth.viewerId?{viewerId:s.auth.viewerId}:{})}))fail(m.id,'provider-offline')
    }else{
      if(s!==provider||m.type!=='response'||!allowedBox(m,4200000)||!await active(s,'pc'))return ws.close(1008)
      const j=pending.get(m.id);if(!j||j.provider!==s)return
      pending.delete(m.id);clearTimeout(j.timer)
      if(j.viewer.auth.device===s.auth.device&&await active(j.viewer,'phone'))send(j.viewer,{type:'response',id:m.id,box:m.box})
      else j.viewer.ws.close(1008)
    }
   }catch{ws.close(1008)}}).finally(()=>queued--)
  })
 })
 const heartbeat=setInterval(()=>{for(const s of connections){if(!s.alive){s.ws.terminate();continue}s.alive=false;s.ws.ping()}},25000);heartbeat.unref?.()
 return {upgrade(req,socket,head){if(req.url!==path)return false;if((req.headers.origin&&!allowedOrigins.has(req.headers.origin))||connections.size>=8){socket.end('HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n');return true}wss.handleUpgrade(req,socket,head,c=>wss.emit('connection',c));return true},close(){clearInterval(heartbeat);for(const a of admissions.values())clearTimeout(a.timer);admissions.clear();for(const j of pending.values())clearTimeout(j.timer);pending.clear();for(const s of connections)s.ws.terminate();wss.close()}}
}
