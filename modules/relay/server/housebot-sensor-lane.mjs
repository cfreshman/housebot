// Dedicated sensor relay. All sensor metadata and media encrypted end-to-end; no relay persistence.
const path='/realtime/v1?lane=housebot-sensor',uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/,max=1_016_512;
export function housebotSensorLane({authorize,paired,currentOwner,allowedOrigins,WebSocketServerImpl,now=Date.now}){
 const wss=new WebSocketServerImpl({noServer:true,maxPayload:max+72,perMessageDeflate:false}),connections=new Set(),admissions=new Map(),viewers=new Map();let provider=null;
 function send(s,m,binary=false){if(s?.ws.readyState!==1||s.ws.bufferedAmount>4*max)return false;s.ws.send(binary?m:JSON.stringify(m),{binary});return true}
 async function active(s){const a=s?.auth;if(!a||a.expires<=now()||s.ws.readyState!==1||await currentOwner()!==a.device)return false;
 if(a.role==='sensor')return provider?.auth?.device===a.device&&await active(provider)
 const p=await paired(a.token,a.device);return a.role==='pc'&&a.scope!=='speech'&&p?.role==='pc'&&p.device===a.device}
 function clean(s){connections.delete(s);clearTimeout(s.timer);for(const t of s.pending.values())clearTimeout(t);s.pending.clear();for(const [id,x] of admissions)if(x.viewer===s||x.provider===s){clearTimeout(x.timer);admissions.delete(id);x.viewer.ws.close(1008)}
 if(provider===s){provider=null;for(const v of viewers.values())v.ws.close(1008)}else if(s.auth?.viewerId&&viewers.get(s.auth.viewerId)===s)viewers.delete(s.auth.viewerId)}
 wss.on('connection',ws=>{const s={ws,auth:null,pending:new Map(),alive:true,admitting:false};connections.add(s);s.timer=setTimeout(()=>ws.close(1008),5000);let chain=Promise.resolve(),queued=0;
 ws.on('pong',()=>s.alive=true);ws.on('error',()=>{});ws.on('close',()=>clean(s));
 ws.on('message',(raw,binary)=>{if(queued>=12)return ws.close(1008);queued++;chain=chain.then(async()=>{try{
 if(!s.auth){if(binary||raw.length>2048)return ws.close(1008);const m=JSON.parse(String(raw));if(m.type==='auth'){const a=await authorize(m.ticket);if(!a||a.role!=='pc'||a.scope==='speech')return ws.close(1008);s.auth=a;if(!await active(s))return ws.close(1008);const old=provider;provider=s;if(old&&old!==s)old.ws.close(1008);clearTimeout(s.timer);s.timer=setTimeout(()=>ws.close(1008),Math.max(1,a.expires-now()));send(s,{type:'ready'});return}
 if(m.type!=='resume'||s.admitting||!uuid.test(m.viewerId||'')||typeof m.credential!=='string'||!provider||!await active(provider))return ws.close(1008);
 s.admitting=true;const id=crypto.randomUUID();clearTimeout(s.timer);const p=provider,timer=setTimeout(()=>{admissions.delete(id);ws.close(1008)},12000);admissions.set(id,{viewer:s,provider:p,timer,requestedViewer:m.viewerId});if(!send(p,{type:'admit',id,input:m})){clearTimeout(timer);admissions.delete(id);ws.close(1008)}return}
 if(!await active(s))return ws.close(1008);
 if(s===provider){
 if(!binary){if(raw.length>2048)return ws.close(1008);const m=JSON.parse(String(raw)),a=admissions.get(m.id);if(m.type!=='admission'||!a||a.provider!==s)return;clearTimeout(a.timer);admissions.delete(m.id);const v=a.viewer;if(m.ok!==true||m.viewerId!==a.requestedViewer||!uuid.test(m.viewerId||'')||v.ws.readyState!==1)return v.ws.close(1008);
 const old=viewers.get(m.viewerId);if(old&&old!==v)old.ws.close(1008);v.auth={role:'sensor',device:s.auth.device,viewerId:m.viewerId,expires:Math.min(s.auth.expires,now()+600000)};viewers.set(m.viewerId,v);v.timer=setTimeout(()=>v.ws.close(1008),Math.max(1,v.auth.expires-now()));send(v,{type:'ready'});return}
 if(raw.length<72+28||raw.length>max+72)return ws.close(1008);const viewerId=raw.subarray(0,36).toString('ascii'),id=raw.subarray(36,72).toString('ascii'),v=viewers.get(viewerId);if(!uuid.test(id)||!v||!await active(v))return;const t=v.pending.get(id);if(!t)return;v.pending.delete(id);clearTimeout(t);if(!send(v,raw.subarray(36),true))v.ws.close(1008);return
 }
 if(s.auth.role!=='sensor'||!binary||raw.length<36+28||raw.length>max+36||s.pending.size>=8||[...viewers.values()].reduce((n,v)=>n+v.pending.size,0)>=32)return ws.close(1008);
 const id=raw.subarray(0,36).toString('ascii');if(!uuid.test(id)||s.pending.has(id))return ws.close(1008);
 const timer=setTimeout(()=>{s.pending.delete(id);s.ws.close(1008)},25000);s.pending.set(id,timer);
 if(!send(provider,Buffer.concat([Buffer.from(s.auth.viewerId,'ascii'),raw]),true)){s.pending.delete(id);clearTimeout(timer);s.ws.close(1008)}
 }catch{ws.close(1008)}}).finally(()=>queued--)})
 });
 const heartbeat=setInterval(()=>{for(const s of connections){if(!s.alive){s.ws.terminate();continue}s.alive=false;s.ws.ping()}},25000);heartbeat.unref?.();
 return {upgrade(req,socket,head){if(req.url!==path)return false;if((req.headers.origin&&!allowedOrigins.has(req.headers.origin))||connections.size>=12){socket.end('HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n');return true}wss.handleUpgrade(req,socket,head,c=>wss.emit('connection',c));return true},close(){clearInterval(heartbeat);for(const s of connections)s.ws.terminate();wss.close()}};
}

