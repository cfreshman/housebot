const encode=b=>typeof Buffer!=='undefined'?Buffer.from(b).toString('base64url'):btoa(Array.from(b,x=>String.fromCharCode(x)).join('')).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')
const decode=s=>typeof Buffer!=='undefined'?new Uint8Array(Buffer.from(s,'base64url')):Uint8Array.from(atob(s.replace(/-/g,'+').replace(/_/g,'/')),x=>x.charCodeAt(0))
const utf=new TextEncoder(),dec=new TextDecoder()
const kind={request:'housebot-rpc-request-v1',response:'housebot-rpc-response-v1'}
// Binary media never gets nested base64; one encrypted outer transport encoding.
export async function sealRpc(keys,id,side,value){
 let plain
 const bytes=value?.data?.bytes
 if(side==='response'&&bytes instanceof Uint8Array){
  const {bytes:_,...meta}=value.data,header=utf.encode(JSON.stringify({...value,data:meta}))
  plain=new Uint8Array(8+header.length+bytes.length);plain.set([72,66,49,0]);new DataView(plain.buffer).setUint32(4,header.length);plain.set(header,8);plain.set(bytes,8+header.length)
 }else plain=utf.encode(JSON.stringify(value))
 return encode(await keys.photoSeal(plain,id,kind[side]))
}
export async function openRpc(keys,id,side,box,from){
 const plain=await keys.photoOpen(decode(box),id,from,kind[side])
 if(side==='response'&&plain.length>=8&&plain[0]===72&&plain[1]===66&&plain[2]===49&&plain[3]===0){
  const n=new DataView(plain.buffer,plain.byteOffset,plain.byteLength).getUint32(4)
  if(n<=0||n>1048576||8+n>=plain.length)throw Error('Invalid binary metadata')
  const value=JSON.parse(dec.decode(plain.subarray(8,8+n)))
  value.data.bytes=plain.slice(8+n);return value
 }
 return JSON.parse(dec.decode(plain))
}
export function createClient({url,ticket,keys,WebSocketImpl=globalThis.WebSocket,onState=()=>{}}){
 let ws=null,ready=false,current=null
 function close(){const s=ws;ws=null;ready=false;s?.close();if(current){clearTimeout(current.timer);current.reject(Error('Disconnected'));current=null}onState('offline')}
 async function connect(){
  if(ready)return;if(ws)throw Error('Connecting')
  const t=await ticket()
  await new Promise((ok,no)=>{
   const s=ws=new WebSocketImpl(url);const deadline=setTimeout(()=>{close();no(Error('Connection timed out'))},5000)
   s.addEventListener('open',()=>s.send(JSON.stringify(t.type?t:{type:'auth',ticket:t.ticket})))
   s.addEventListener('error',()=>{clearTimeout(deadline);no(Error('Connection unavailable'));if(s===ws)close()})
   s.addEventListener('close',()=>{clearTimeout(deadline);no(Error('Connection closed'));if(s===ws)close()})
   s.addEventListener('message',async ev=>{
    if(s!==ws)return
    let p=null
    try{const m=JSON.parse(ev.data)
     if(m.type==='ready'){ready=true;clearTimeout(deadline);onState('connected');ok();return}
     p=current;if(!p||p.id!==m.id)return
     current=null;clearTimeout(p.timer)
     if(m.type==='unavailable'){p.reject(Error(m.reason));return}
     if(m.type!=='response'){p.reject(Error('Invalid response'));return}
     const value=await openRpc(keys,m.id,'response',m.box,'pc')
     if(value.ok!==true)throw Error(value.error||'Unavailable')
     p.resolve(value.data)
    }catch(e){if(p)p.reject(e);else close()}
   })
  })
 }
 async function request(op,input={}){
  if(!ready)await connect()
  if(current)throw Error('One Housebot request at a time')
  const id=crypto.randomUUID(),box=await sealRpc(keys,id,'request',{op,input})
  if(!ready||current)throw Error('Connection unavailable')
  return new Promise((resolve,reject)=>{const p={id,resolve,reject,timer:setTimeout(()=>{if(current===p){current=null;reject(Error('Request timed out'))}},20000)};current=p;ws.send(JSON.stringify({type:'request',id,box}))})
 }
 return {connect,request,close}
}
