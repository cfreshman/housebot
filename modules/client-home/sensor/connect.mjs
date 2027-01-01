import {identity,channel} from '/keys.mjs'
import {get,put} from '/store.mjs'
const wsUrl=()=>location.origin.replace(/^http/,'ws')+'/realtime/v1?lane=housebot'
export async function setupHousebotPair(grant){
 if(!/^[\w-]{43}$/.test(grant||''))throw Error('Pairing QR expired or invalid')
 const self=await identity(),ws=new WebSocket(wsUrl())
 try{
  const result=await new Promise((resolve,reject)=>{
   const t=setTimeout(()=>reject(Error('Station pairing timed out')),14000)
   ws.addEventListener('open',()=>ws.send(JSON.stringify({type:'pair',grant,pk:self.pk,scope:'housebot-sensor'})))
   ws.addEventListener('message',e=>{const m=JSON.parse(e.data);clearTimeout(t);if(m.type==='ready'&&m.viewerId&&m.credential&&m.desk)resolve(m);else reject(Error('Pairing refused'))},{once:true})
   ws.addEventListener('close',()=>{clearTimeout(t);reject(Error('QR expired or already used'))},{once:true})
   ws.addEventListener('error',()=>{clearTimeout(t);reject(Error('Pairing unavailable'))},{once:true})
  })
  const scoped={privateKey:self.privateKey,pk:self.pk,viewerId:result.viewerId,credential:result.credential,desk:result.desk}
  await put('housebotIpadSensorDeviceV2',scoped);return scoped
 }finally{ws.close()}
}
export async function scopedConnection(grant){
 const self=grant?await setupHousebotPair(grant):await get('housebotIpadSensorDeviceV2')
 if(!self?.privateKey||!self.viewerId||!self.credential||!self.desk)return null
 return {keys:await channel(self,self.desk,'phone',self.viewerId),ticket:async()=>({type:'resume',viewerId:self.viewerId,credential:self.credential})}
}
