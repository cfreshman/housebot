import {randomBytes,randomUUID,createHash,scrypt,timingSafeEqual} from 'node:crypto'
import {sensorEnrollment} from './sensor-enrollment.mjs'
import {promisify} from 'node:util'
import {readFile,writeFile,rename} from 'node:fs/promises'
import {createServer} from 'node:http'
const derive=promisify(scrypt),hash=x=>createHash('sha256').update(x).digest('hex'),secret=()=>randomBytes(32).toString('base64url'),valid=/^[A-Za-z0-9_-]{43}$/
const eq=(a,b)=>typeof a==='string'&&typeof b==='string'&&a.length===b.length&&timingSafeEqual(Buffer.from(a),Buffer.from(b))
export function createPairAuthority({file,origin,publicOrigin=origin,publicPath='/housebot/',owner=()=>null,now=Date.now}){
 const target=new URL(publicOrigin);if(publicOrigin!==origin&&(target.protocol!=='https:'||target.port||target.origin!==publicOrigin)||!['/','/housebot/'].includes(publicPath))throw Error('Expected exact owner configured public pairing target');
 const publicTarget=target.origin+publicPath,legacyTarget=new URL(origin).origin+'/housebot/';
 let qr=null,serial=Promise.resolve();const phoneInvites=new Map()
 const locked=f=>{const p=serial.then(f);serial=p.catch(()=>{});return p}
 async function read(){try{return JSON.parse(await readFile(file,'utf8'))}catch(e){if(e.code==='ENOENT')return {password:null,grants:[]};throw e}}
 async function save(x){const tmp=file+'.'+randomUUID()+'.tmp';await writeFile(tmp,JSON.stringify(x),{flag:'wx',mode:0o600});await rename(tmp,file)}
 async function status(){return {configured:!!(await read()).password}}
 function issue(action,password,destination='public'){return locked(async()=>{
   if(!['public','legacy'].includes(destination))throw Object.assign(Error('Invalid pairing destination'),{status:400});
   if(!owner())throw Object.assign(Error('Turtle Hares owner unavailable'),{status:503})
   if(typeof password!=='string'||!password.length||password.length>256)throw Object.assign(Error('Password required'),{status:400})
   const db=await read()
   if(action==='create'&&!db.password){const salt=randomBytes(16).toString('hex');const key=await derive(password,salt,32);db.password={salt,hash:key.toString('hex')};await save(db)}
   else if(action==='unlock'&&db.password){const key=await derive(password,db.password.salt,32);if(!eq(key.toString('hex'),db.password.hash))throw Object.assign(Error('Incorrect password'),{status:401})}
   else throw Object.assign(Error('Password state changed'),{status:409})
   const token=secret(),expiresAt=now()+120000;qr={hash:hash(token),expiresAt,owner:owner()};return {url:(destination==='legacy'?legacyTarget:publicTarget)+'#pair='+token,expiresAt}
 })}
 // Inviting phone is authenticated by the existing owner RPC. Use the same
 // one-use token format and grant path as Station, scoped to the chosen device role.
 async function managePhoneInvite(op,input,ctx){return locked(async()=>{
   const current=owner(),viewer=ctx?.viewerId??null
   if(!current||!ctx?.active?.())throw Error('Owner required')
   if(viewer!==null){const db=await read();if(!db.grants.some(g=>g.viewerId===viewer&&g.owner===current&&g.scope==='housebot-app'))throw Error('Owner required')}
   if(owner()!==current||!ctx.active())throw Error('Owner changed')
   if(op==='pair.invite.issue'){
     const scope=input?.scope,target=input?.target??'public';if(!['housebot-app','housebot-sensor'].includes(scope)||!['public','legacy'].includes(target))throw Error('Invalid pairing role or destination')
     const token=secret(),id=randomUUID(),expiresAt=now()+120000
     const x={id,hash:hash(token),owner:current,viewer,scope,expiresAt,scanned:false,used:false}
     phoneInvites.set(id,x);const timer=setTimeout(()=>{if(phoneInvites.get(id)===x)phoneInvites.delete(id)},120000);timer.unref?.()
     const base=target==='legacy'?legacyTarget:publicTarget;const url=scope==='housebot-sensor'?new URL('/housebot/sensor/',base).href:base;return {id,expiresAt,url:url+'#pair='+token}
   }
   if(op!=='pair.invite.status')throw Error('Unknown pairing operation')
   const x=phoneInvites.get(input?.id)
   if(!x||x.owner!==current||x.viewer!==viewer||x.expiresAt<=now())return {status:'unavailable'}
   return {id:x.id,status:x.scanned?'scanned':'waiting',expiresAt:x.expiresAt}
 })}
 const enrollment=sensorEnrollment({owner,lookup,now,grantSensor:({pk,desk,current,valid})=>locked(async()=>{
  const db=await read()
  if(!valid()||!current||owner()!==current)return null
  const viewerId=randomUUID(),credential=secret()
  db.grants.push({viewerId,hash:hash(credential),pk,owner:current,scope:'housebot-sensor'})
  await save(db);return {viewerId,credential,desk,pk}
 })})
 function admit(input,deskPk){
  if(input?.flow==='display-v1')return enrollment.start(input,deskPk)
  return locked(async()=>{
   const db=await read(),current=owner();if(!current)return null
   if(input.type==='pair'){
    if(input.scope!==undefined&&input.scope!=='housebot-sensor')return null;
    if(!valid.test(input.grant||'')||typeof input.pk!=='string'||!/^B[\w-]{86}$/.test(input.pk))return null
    const grantHash=hash(input.grant),scope=input.scope??'housebot-app'
    const station=qr&&qr.owner===current&&qr.expiresAt>now()&&eq(grantHash,qr.hash)
    const phone=station?null:[...phoneInvites.values()].find(x=>!x.used&&x.owner===current&&x.expiresAt>now()&&x.scope===scope&&(x.viewer===null||db.grants.some(g=>g.viewerId===x.viewer&&g.owner===current&&g.scope==='housebot-app'))&&eq(grantHash,x.hash))
    if(!station&&!phone)return null
    // Validated scan acknowledgement is independent of successful durable grant.
    // Consume once before issuing the same scoped credential; legacy peer remains unchanged.
    if(station)qr=null;else{phone.scanned=true;phone.used=true}
    const viewerId=randomUUID(),credential=secret();db.grants.push({viewerId,hash:hash(credential),pk:input.pk,owner:current,scope});await save(db)
    return {viewerId,credential,desk:deskPk,pk:input.pk}
   }
   if(input.type==='resume'&&valid.test(input.credential||'')){
     const g=db.grants.find(x=>x.viewerId===input.viewerId&&x.owner===current&&eq(x.hash,hash(input.credential)))
     if(g)return {viewerId:g.viewerId,desk:deskPk,pk:g.pk}
   }
   return null
 })}
 async function lookup(id){const db=await read();return db.grants.find(x=>x.viewerId===id&&x.owner===owner())||null}
 async function listSensorViewers(){const current=owner();if(!current)throw Error('Owner unavailable');const db=await read();if(owner()!==current)throw Error('Owner changed');return db.grants.filter(x=>x.owner===current&&x.scope==='housebot-sensor').map(x=>x.viewerId)}
 return {status,issue,admit,lookup,listSensorViewers,manageSensor:enrollment.manage,managePhoneInvite}
}
export function startPairingLoopback(authority,{port=18784,stationIntercom=null,stationGuestFeeds=null}={}){
 const server=createServer(async(req,res)=>{
  const reply=(status,data)=>{res.writeHead(status,{'content-type':'application/json','cache-control':'private, no-store','x-content-type-options':'nosniff'});res.end(JSON.stringify(data))}
  if(req.socket.remoteAddress!=='127.0.0.1'||req.headers.host!=='127.0.0.1:'+port)return reply(404,{error:'Unavailable'})
  if(req.url==='/guest-feeds'&&stationGuestFeeds){try{if(req.method!=='POST'||!String(req.headers['content-type']).startsWith('application/json'))return reply(405,{error:'Unavailable'});let raw='';for await(const b of req){raw+=b;if(raw.length>2048)return reply(413,{error:'Request too large'})}const input=JSON.parse(raw);if(input?.action!=='list'||Object.keys(input).length!==1)return reply(400,{error:'Invalid request'});return reply(200,await stationGuestFeeds())}catch{return reply(503,{error:'Feed unavailable'})}}
  if(req.url==='/intercom'&&stationIntercom){try{if(req.method!=='POST'||!String(req.headers['content-type']).startsWith('application/json'))return reply(405,{error:'Unavailable'});let raw='';for await(const b of req){raw+=b;if(raw.length>2048)return reply(413,{error:'Request too large'})}return reply(200,await stationIntercom(JSON.parse(raw)))}catch{return reply(503,{error:'Intercom unavailable'})}}
  if(req.url!=='/pairing')return reply(404,{error:'Unavailable'})
  try{if(req.method==='GET')return reply(200,await authority.status())
   if(req.method!=='POST'||!String(req.headers['content-type']).startsWith('application/json'))return reply(405,{error:'Unavailable'})
   let raw='';for await(const b of req){raw+=b;if(raw.length>2048)return reply(413,{error:'Request too large'})}
   const input=JSON.parse(raw);return reply(200,await authority.issue(input.action,input.password,input.target))
  }catch(e){reply(e.status||503,{error:e.status===401?'Incorrect password':e.status===409?'Password state changed':'Pairing unavailable'})}
 })
 server.listen(port,'127.0.0.1');return server
}

