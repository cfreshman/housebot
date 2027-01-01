// Isolated enrollment slice. No media loop, cloud dependencies or agent process.
import {createServer} from 'node:http'
import {readFile} from 'node:fs/promises'
import {join,resolve} from 'node:path'
import {fileURLToPath} from 'node:url'
import {parseArgs} from 'node:util'
import {spawn} from 'node:child_process'
import {createPairAuthority} from '../services/enrollment/housebot-pairing.mjs'
import {hostId} from '../services/enrollment/profile.mjs'
import {qrcode} from '../packages/enrollment/vendor/pair-code.mjs'
import {installation,ownerViews} from '../services/providers/installed.mjs'
import {appName,installedAppName,lockup,manifestFor} from '../packages/ui/brand.mjs'
import {python} from './runtime.mjs'
import {browserProvider,verifyMediaPython} from '../services/providers/browser.mjs'
import {captureRuntime} from '../services/scan/runtime.mjs'
const root=fileURLToPath(new URL('../',import.meta.url))
const read=async path=>JSON.parse(await readFile(path,'utf8'))
const style={housebot:'home',harness:'harness',device:null}
export function terminalQR(url){
 const lines=[]
 const qr=qrcode(0,'M');qr.addData(url,'Byte');qr.make()
 const n=qr.getModuleCount(),dark=(x,y)=>x>=0&&y>=0&&x<n&&y<n&&qr.isDark(y,x)
 for(let y=-4;y<n+4;y+=2){
   let line=''
   for(let x=-4;x<n+4;x++)line+=dark(x,y)?dark(x,y+1)?' ':'▄':dark(x,y+1)?'▀':'█'
  lines.push(line)
 }
 return lines
}
async function capabilities(folder,viewerId,caps){
 return new Promise((ok,no)=>{
  const p=spawn(python,['-B',join(root,'services/enrollment/browser-register.py'),join(folder,'endpoints.sqlite')],{windowsHide:true,stdio:['pipe','pipe','ignore']})
  let out=''
  p.stdout.on('data',s=>out+=s);p.on('error',no);p.stdin.on('error',no)
  p.on('close',n=>{try{if(n!==0)throw Error('Registration failed');ok(JSON.parse(out))}catch(e){no(e)}})
  p.stdin.end(JSON.stringify({viewerId,caps}))
 })
}
async function home(folder,adapters){
 const config=await read(join(folder,'home.json')), desk=await read(join(folder,'identity.json'))
 const a=createPairAuthority({owner:()=>desk.owner,file:join(folder,'grants.json'),origin:config.origin})
 const harness=config.harness===true
 const controller=harness&&config.providers?.controllerFile
 const reads=controller?(await import('../harness/provider.mjs')).controllerReads(controller):null
 const mediaPython=config.media?.python
 if(mediaPython)verifyMediaPython(mediaPython)
 const scan=captureRuntime({folder,owner:()=>desk.owner,python:mediaPython,threads:config.media?.threads??1})
 const browser=mediaPython?await browserProvider({folder,desk,registry:a,python:mediaPython,scan}):null
 const existing=installation(config.providers,reads)
 const attached=!!(existing.owner||adapters?.owner)
 const portable=browser&&!attached?{owner:browser.owner,inventory:true,media:browser.owner}:{}
 const views=ownerViews({...portable,...existing,...adapters})
 await scan.load()
 const space=harness?await (await import('../harness/workspace.mjs')).workspace({folder,owner:desk.owner,deliver:adapters?.deliver}):null
 const info={name:config.name,harness,preview:false,providers:views.info,delivery:space?.delivery===true,scan:true,browserMedia:!!browser,installedRoom:attached}
 const resume=async auth=>{
   const x=await a.admit({type:'resume',viewerId:auth?.viewerId,credential:auth?.credential},desk.pk)
   if(!x)throw Error('Not paired')
   return a.lookup(x.viewerId)
 }
 return {config,info,close:()=>{space?.close();browser?.close();scan.close()},ownerQR:()=>a.issue('unlock',desk.issuer),async api(path,data,active){
   if(path==='/api/admit'){
     if(data.type!=='pair')throw Error('Pair only')
     const grant=await a.admit(data,desk.pk)
     if(!grant&&data.flow==='display-v1')return null
     if(!grant)throw Error('No grant')
     return {type:'ready',viewerId:grant.viewerId,credential:grant.credential,desk:grant.desk}
   }
   const g=await resume(data.auth)
   const {op,input}=data
   if(path==='/api/owner'&&g.scope==='housebot-app'){
     const ctx={viewerId:g.viewerId,active}
     if(op==='room.capture')return scan.capture(input,ctx)
     if(op==='scan.list')return scan.list()
     if(op==='scan.points')return scan.points(input)
     if(op==='browser.inventory'&&browser)return browser.inventory(ctx)
     if(op==='browser.snapshot'&&browser)return browser.owner({op:'camera.snapshot',input},ctx)
     if(op==='harness.workspace'&&space){
       return localRequest(space,input,active)
     }
     if(op==='provider.read'){
       if(['agents','health'].includes(input.view)&&!harness)throw Error('Harness unavailable')
       const value=await views.read(input,ctx)
       const current=await a.lookup(g.viewerId)
       if(!active()||current?.scope!=='housebot-app'||current.pk!==g.pk)throw Error('Owner changed')
       return value
     }
     return a.provide(op,input,ctx)
   }
   if(path==='/api/device'&&g.scope==='housebot-sensor'){
     if(op==='media.sample'&&browser)return browser.accept(g,input,active)
     if(op==='media.stop'&&browser)return browser.stop(g,input.sourceId)
     if(op==='read')return {configured:!!g.device,roomHint:g.device?.location??null,geometry:null,...g.device,id:hostId(g.viewerId)}
     if(op==='register'&&typeof input.name==='string'&&input.name.trim()){
       const sources=await capabilities(folder,g.viewerId,input.caps)
       return a.complete(g.viewerId,g.scope,{name:input.name.trim(),roomHint:input.roomHint??input.location,capabilities:sources},active)
     }
   }
   throw Error('Unavailable')
 }}
}
async function localRequest(space,{operation,args},active){
 try{return {result:await space.run(operation,args,active)}}
 catch(e){
  const internal=e.code?.startsWith('ERR_')||e instanceof TypeError||e instanceof ReferenceError
  return {error:internal?'Workspace request failed. Refresh this view.':e.message}
 }
}
async function sample(origin,harness){
 const {fixture,host,microphone,camera}=await import('../tests/fixtures/home.mjs')
 const f=await fixture(origin,harness)
 const types={mic:microphone,camera,...(harness?{host}:{})}
 const sessions={housebot:await f.ownerSession('housebot'),harness:await f.ownerSession('housebot harness')}
 const pending=new Map()
 for(const target of [microphone,camera,...(harness?[host]:[])]){
  const s=await f.display(target)
  await sessions.housebot('device.enroll.approve',{id:s.url.split('=').pop()})
  await s.done
 }
 const space=harness?await (await import('../harness/workspace.mjs')).workspace({owner:'preview'}):null
 if(space)await (await import('../tests/fixtures/workspace-seed.mjs')).seed(space)
 return {info:{preview:true,harness,name:'Sample home'},close:()=>{space?.close();return f.close()},async api(path,{op,input,app}){
  if(path!=='/api/owner')throw Error('Preview only')
  if(op==='harness.workspace'&&space)return localRequest(space,input,()=>true)
  if(op==='preview.start'){
   if(!Object.hasOwn(types,input.type))throw Error('Unavailable')
   const s=await f.display(types[input.type])
   const id=s.url.split('=').pop()
   pending.set(id,s)
   setTimeout(()=>{s.stop();pending.delete(id)},120000).unref()
   return {url:s.url}
  }
  if(op==='preview.finish'){
   const s=pending.get(input.id)
   if(!s)throw Error('Unavailable')
   const result=await s.done;pending.delete(input.id);return result
  }
  return sessions[app==='harness'&&harness?'harness':'housebot'](op,input)
 }}
}
export async function serve({folder,preview=false,harness=false,port=0,adapters}){
 let service=preview?null:await home(folder,adapters)
 let origin=service?.config.origin
 const theme=await readFile(join(root,'packages/ui/theme.css'),'utf8')
 const background=theme.match(/--workspace:\s*(#[a-f0-9]{3,6});/i)[1].replace(/^#([a-f0-9])([a-f0-9])([a-f0-9])$/i,'#$1$1$2$2$3$3')
 const server=createServer(async(req,res)=>{
  res.setHeader('Cache-Control','no-store')
  res.setHeader('Referrer-Policy','no-referrer')
  res.setHeader('X-Content-Type-Options','nosniff')
  const send=(code,data,mime='application/json')=>{
   const binary=Buffer.isBuffer(data)&&/^(image|font)\//.test(mime)
   res.writeHead(code,{'content-type':binary?mime:mime+'; charset=utf-8'})
   res.end(mime==='application/json'?JSON.stringify(data):data)
  }
  try{
   if(!service)return send(503,{})
   const path=req.url
   if(req.method==='POST'&&path.startsWith('/api/')){
    if(req.headers.origin!==origin||!req.headers['content-type']?.startsWith('application/json'))return send(403,{})
    let text=''
    req.setEncoding('utf8')
    // Project import uses the existing 32 MiB text budget plus JSON escaping and envelope.
    const max=path==='/api/owner'&&service.info.harness?6*32*1024*1024+1024*1024:
      path==='/api/device'&&service.info.browserMedia?2*1024*1024:65536
    for await(const chunk of req){text+=chunk;if(text.length>max)return send(413,{})}
    return send(200,path==='/api/info'?service.info:await service.api(path,JSON.parse(text),()=>!res.destroyed))
   }
   if(req.method!=='GET')return send(405,{})
   if(path==='/'){res.writeHead(302,{location:'/housebot/'});return res.end()}
   const app=/^\/(housebot|harness|device)\/$/.exec(path)?.[1]
   if((path.startsWith('/harness/')||path.startsWith('/apps/harness/'))&&!service.info.harness)return send(404,{})
   const manifest=/^\/(housebot|harness)\/manifest\.webmanifest$/.exec(path)
   if(manifest)return send(200,JSON.stringify(manifestFor(manifest[1],background)),'application/manifest+json')
   if(path==='/noto-sans-mono.ttf')return send(200,await readFile(join(root,'packages/ui/fonts/noto-sans-mono.ttf')),'font/ttf')
   const asset=/^\/(?:housebot\/|harness\/)?(housebot\.svg|favicon\.ico|apple-touch-icon\.png|icon-(?:16|32|48|180|192|512|1024)\.png)$/.exec(path)
   if(asset){
    const harnessIcon=path.startsWith('/harness/');let file=asset[1]==='apple-touch-icon.png'?'icon-180.png':asset[1];if(harnessIcon)file=file==='housebot.svg'?'harness-icon.svg':file==='favicon.ico'?'harness-favicon.ico':'harness-'+file
    const type=file.endsWith('.svg')?'image/svg+xml':file.endsWith('.ico')?'image/x-icon':'image/png'
    return send(200,await readFile(join(root,'packages/ui/icons',file)),type)
   }
   if(path==='/harness/store/table-data.mjs'&&service.info.harness)return send(200,await readFile(join(root,path)),'text/javascript')
   if(app){
    const page=(await readFile(join(root,'packages/ui/shell.html'),'utf8')).replace('{{app}}',app)
     .replaceAll('{{name}}',installedAppName(app)).replace('{{lockup}}',lockup(app)).replace('{{background}}',background)
     .replace('{{manifest}}',app==='device'?'':`<link rel="manifest" href="/${app}/manifest.webmanifest">`)
      .replace('href="/housebot.svg"',app==='harness'?'href="/harness/housebot.svg"':'href="/housebot.svg"').replace('href="/icon-32.png"',app==='harness'?'href="/harness/icon-32.png"':'href="/icon-32.png"').replace('href="/apple-touch-icon.png"',app==='harness'?'href="/harness/apple-touch-icon.png"':'href="/apple-touch-icon.png"')
     .replace('{{styles}}',style[app]?`<link rel="stylesheet" href="/apps/${app}/${style[app]}.css">`:'')
    return send(200,page,'text/html')
   }
   if(!/^\/(?:apps\/(?:housebot|harness|device)|packages\/(?:ui|wire|providers|media(?:\/intercom)?|devices\/browser|enrollment(?:\/vendor)?))\/[\w-]+\.(?:css|mjs|js)$/.test(path))return send(404,{})
   return send(200,await readFile(join(root,path)),path.endsWith('.css')?'text/css':'text/javascript')
  }catch{send(403,{error:'Unavailable'})}
 })
 await new Promise((ok,no)=>{server.once('error',no);server.listen(service?.config.port??port,'127.0.0.1',ok)})
 origin??='http://127.0.0.1:'+server.address().port
 try{if(preview)service=await sample(origin,harness)}catch(e){server.close();throw e}
 return {origin,ownerQR:service.ownerQR,close:async()=>{server.closeAllConnections();server.close();await service.close?.()}}
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const {values:v}=parseArgs({options:{data:{type:'string'},preview:{type:'boolean'},harness:{type:'boolean'},'owner-qr':{type:'boolean'}}})
 if(!!v.data===!!v.preview)throw Error('Choose --data <home folder> or --preview')
 const server=await serve({folder:v.data,preview:v.preview,harness:v.harness})
 console.log(server.origin+'/housebot/')
 if(v['owner-qr']&&server.ownerQR){
  const invitation=await server.ownerQR()
  console.log('Scan privately with the owner phone. Valid for two minutes.')
  console.log(terminalQR(invitation.url).join('\n'))
 }
 for(const sig of ['SIGINT','SIGTERM'])process.once(sig,async()=>{await server.close();process.exit(0)})
}
