export function stationMirrorClient({url,ticket,role,keys,source,onFrame,onState=()=>{},WebSocketImpl=globalThis.WebSocket,enabled=()=>true}){
 let s=null,retry=null,attempt=0,running=false,generation=0,wanted=false,timer=null,busy=false,seq=-1
 const base64=b=>{if(typeof Buffer!=='undefined')return Buffer.from(b).toString('base64url');let a='';for(let i=0;i<b.length;i+=16384)a+=String.fromCharCode(...b.subarray(i,i+16384));return btoa(a).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')}
 const unbase64=s=>{if(typeof Buffer!=='undefined')return new Uint8Array(Buffer.from(s,'base64url'));return Uint8Array.from(atob(s.replace(/-/g,'+').replace(/_/g,'/')),c=>c.charCodeAt(0))}
 function reconnect(){if(running&&enabled()){clearTimeout(retry);retry=setTimeout(()=>{retry=null;void connect()},Math.min(8000,250*2**Math.min(attempt++,5)))}}
 function deactivate(){wanted=false;clearTimeout(timer);timer=null;seq=-1;void source?.stop?.().catch(()=>{})}
 async function pump(){
   if(busy||!wanted||!s||s.readyState!==1)return
   busy=true;const socket=s,reader=keys()
   try{
    await source.demand()
    const f=await source.frame()
    if(f&&Number.isSafeInteger(f.seq)&&f.seq!==seq&&Math.abs(Date.now()-f.at)<=2000&&socket.bufferedAmount<128000&&wanted&&reader&&reader===keys()&&socket===s){
      const id=crypto.randomUUID(),box=await reader.photoSeal(f.bytes,id,'station-frame')
      if(wanted&&socket===s&&socket.readyState===1&&socket.bufferedAmount<128000){socket.send(JSON.stringify({type:'frame',id,at:f.at,box:base64(box)}));seq=f.seq}
    }
   }catch{}finally{busy=false;if(wanted&&socket===s)timer=setTimeout(pump,100)}
 }
 async function connect(){
  if(s||!running||!enabled())return;const g=++generation
  try{
   const t=await ticket();if(!running||generation!==g||!enabled())return
   if(!t?.ticket)throw Error('Ticket unavailable')
   const socket=new WebSocketImpl(url);s=socket
   socket.addEventListener('open',()=>{if(socket===s)socket.send(JSON.stringify({type:'auth',ticket:t.ticket}))})
   socket.addEventListener('message',async event=>{
    if(socket!==s)return;let m;try{m=JSON.parse(event.data)}catch{return}
    if(m.type==='ready'){attempt=0;onState('connected');return}
    if(role==='pc'&&m.type==='demand'){
      if(m.active&&!wanted){wanted=true;void pump()}else if(!m.active&&wanted)deactivate()
      return
    }
    if(role!=='phone'||m.type!=='frame'||typeof m.id!=='string'||typeof m.box!=='string'||m.box.length>900000||Math.abs(Date.now()-m.at)>5000)return
    const reader=keys();if(!reader)return
    try{const bytes=await reader.photoOpen(unbase64(m.box),m.id,'pc','station-frame');if(bytes[0]===255&&bytes[1]===216&&bytes[2]===255&&bytes.at(-2)===255&&bytes.at(-1)===217&&socket===s&&running&&reader===keys())onFrame(bytes,m.at)}catch{}
   })
   socket.addEventListener('close',()=>{if(socket!==s)return;s=null;deactivate();onState('disconnected');reconnect()})
   socket.addEventListener('error',()=>{if(socket===s)socket.close()})
  }catch{if(generation===g)reconnect()}
 }
 return {start(){if(running)return;running=true;void connect()},stop(){running=false;generation++;clearTimeout(retry);retry=null;deactivate();const old=s;s=null;old?.close();onState('disconnected')}}
}
