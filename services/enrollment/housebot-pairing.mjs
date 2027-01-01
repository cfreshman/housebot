import {randomBytes,randomUUID,createHash,scrypt,timingSafeEqual} from 'node:crypto'
import {sensorEnrollment} from './sensor-enrollment.mjs'
import {promisify} from 'node:util'
import {readFile,writeFile,rename} from 'node:fs/promises'
import {hostId} from './profile.mjs'
const derive=promisify(scrypt),hash=x=>createHash('sha256').update(x).digest('hex'),secret=()=>randomBytes(32).toString('base64url'),valid=/^[A-Za-z0-9_-]{43}$/
const eq=(a,b)=>typeof a==='string'&&typeof b==='string'&&a.length===b.length&&timingSafeEqual(Buffer.from(a),Buffer.from(b))
export function createPairAuthority({file,origin,owner=()=>null,now=Date.now,extensions={},legacyProfile=()=>null}){
 let qr=null,serial=Promise.resolve()
 const locked=f=>{const p=serial.then(f);serial=p.catch(()=>{});return p}
 async function read(){try{return JSON.parse(await readFile(file,'utf8'))}catch(e){if(e.code==='ENOENT')return {password:null,grants:[]};throw e}}
 async function save(x){const tmp=file+'.'+randomUUID()+'.tmp';await writeFile(tmp,JSON.stringify(x),{flag:'wx',mode:0o600});await rename(tmp,file)}
 async function status(){return {configured:!!(await read()).password}}
 function issue(action,password){return locked(async()=>{
   if(!owner())throw Object.assign(Error('housebot owner unavailable'),{status:503})
   if(typeof password!=='string'||!password.length||password.length>256)throw Object.assign(Error('Password required'),{status:400})
   const db=await read()
   if(action==='create'&&!db.password){const salt=randomBytes(16).toString('hex');const key=await derive(password,salt,32);db.password={salt,hash:key.toString('hex')};await save(db)}
   else if(action==='unlock'&&db.password){const key=await derive(password,db.password.salt,32);if(!eq(key.toString('hex'),db.password.hash))throw Object.assign(Error('Incorrect password'),{status:401})}
   else throw Object.assign(Error('Password state changed'),{status:409})
   const token=secret(),expiresAt=now()+120000;qr={hash:hash(token),expiresAt,owner:owner()};return {url:origin+'/housebot/#pair='+token,expiresAt}
 })}
 const profiles=new Map([['housebot-sensor','Sensor'],...Object.entries(extensions)])
 if(profiles.has('housebot-app'))throw Error('Owner admission belongs to the existing owner flow')
 // Context is issued by the authenticated publisher. Never deserialize it from the client.
 async function authorize(ctx){
  const current=owner()
  if(!current||!ctx?.active?.())throw Error('Owner required')
  if(ctx.viewerId!=null){
   const auth=await lookup(ctx.viewerId)
   if(!auth||auth.owner!==current||auth.scope!=='housebot-app')throw Error('Owner required')
  }
  if(current!==owner()||!ctx.active())throw Error('Owner changed')
  return current
 }
 const enrollment=sensorEnrollment({owner,now,profiles,authorize,
  alreadyGranted:async(id,current)=>(await read()).grants.some(g=>g.owner===current&&g.enrollmentId===id),
  grantSensor:({scope,id,pk,desk,current,valid})=>locked(async()=>{
  const db=await read()
  if(!valid()||!current||owner()!==current)return null
  if(db.grants.some(g=>g.owner===current&&g.enrollmentId===id))return null
  const viewerId=randomUUID(),credential=secret()
  db.grants.push({viewerId,hash:hash(credential),pk,owner:current,scope,enrollmentId:id})
  await save(db);return {viewerId,credential,desk,pk}
 })})
 function admit(input,deskPk){
  if(input?.flow==='display-v1')return enrollment.start(input,deskPk)
  return locked(async()=>{
   const db=await read(),current=owner();if(!current)return null
   if(input.type==='pair'){
    if(input.scope!==undefined&&input.scope!=='housebot-sensor')return null;
    if(!qr||qr.owner!==current||qr.expiresAt<=now()||!valid.test(input.grant||'')||!eq(hash(input.grant),qr.hash)||typeof input.pk!=='string'||!/^B[\w-]{86}$/.test(input.pk))return null
    // Consume once before issuing a scoped credential. Existing TH peer never changes.
    qr=null;const viewerId=randomUUID(),credential=secret();db.grants.push({viewerId,hash:hash(credential),pk:input.pk,owner:current,scope:input.scope??"housebot-app"});await save(db)
    return {viewerId,credential,desk:deskPk,pk:input.pk}
   }
   if(input.type==='resume'&&valid.test(input.credential||'')){
     const g=db.grants.find(x=>x.viewerId===input.viewerId&&x.owner===current&&eq(x.hash,hash(input.credential)))
     if(g)return {viewerId:g.viewerId,desk:deskPk,pk:g.pk}
   }
   return null
 })}
 async function lookup(id){const db=await read();return db.grants.find(x=>x.viewerId===id&&x.owner===owner())||null}
 function project(g){
  const id=hostId(g.viewerId)
  const prior=legacyProfile(id)??{}
  const label=g.device?.roomHint??g.device?.location??prior.roomHint??prior.location
  const roomHint=typeof label==='string'?label.trim()||null:null
  return {id,scope:g.scope,name:g.device?.name??prior.label??profiles.get(g.scope)??g.scope,
    roomHint,location:roomHint,geometry:g.device?.geometry??prior.geometry??null,
    capabilities:g.device?.capabilities??prior.capabilities??[],
    linkedId:g.device?.linkedId??null}
 }
 async function devices(ctx){
  const current=await authorize(ctx)
  const db=await read()
  if(current!==await authorize(ctx))throw Error('Owner changed')
  return db.grants.filter(g=>g.owner===current&&g.scope&&g.scope!=='housebot-app').map(project)
 }
 // Device configuration uses an already admitted channel, never the QR identifier.
 function complete(viewerId,scope,{name,roomHint,location,capabilities,linkedId},active){
  return locked(async()=>{
   const db=await read(),current=owner()
   const g=db.grants.find(g=>g.owner===current&&g.viewerId===viewerId&&g.scope===scope)
   if(!current||!g||!profiles.has(scope)||!active())throw Error('Device unavailable')
   const old=project(g)
   // A human label has no geometric authority. Keep existing map provenance intact.
   const hint=roomHint??location
   const label=typeof hint==='string'?hint.trim():old.roomHint
   g.device={...g.device,name:name??old.name,roomHint:label,location:label,
             capabilities:capabilities??old.capabilities,linkedId:linkedId??old.linkedId}
   await save(db)
   return project(g)
  })
 }
 function edit(ctx,id,{name,roomHint,location}){
  return locked(async()=>{
   const current=await authorize(ctx),db=await read()
   const g=db.grants.find(g=>g.owner===current&&hostId(g.viewerId)===id&&g.scope&&g.scope!=='housebot-app')
   if(!g||current!==await authorize(ctx))throw Error('Device unavailable')
   if(typeof name!=='string'||!name.trim())throw Error('Enter a device name')
   const hint=roomHint??location
   g.device={...g.device,name:name.trim(),...(typeof hint==='string'?{roomHint:hint.trim(),location:hint.trim()}:{})}
   await save(db)
   return project(g)
  })
 }
 const manageSensor=enrollment.manage
 async function provide(op,input,ctx){
  if(op==='devices.list')return devices(ctx)
  if(op==='devices.edit')return edit(ctx,input.id,input)
  return manageSensor(op,input,ctx)
 }
 return {status,issue,admit,lookup,manageSensor,provide,complete}
}
