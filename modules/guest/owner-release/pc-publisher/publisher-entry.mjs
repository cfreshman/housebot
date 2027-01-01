import {pathToFileURL} from 'node:url'
import {resolve as resolvePath} from 'node:path'
const repoRoot=process.env.TH_REPO_ROOT; if(!repoRoot)throw Error('Set TH_REPO_ROOT to Turtle Hares repository root');
const repoImport=rel=>import(pathToFileURL(resolvePath(repoRoot,rel)).href);
const {loadDesk}=await repoImport("messages/credentials.mjs")
const {link}=await repoImport("messages/link.mjs")
const {channel}=await repoImport("messages/site/public/keys.mjs")
const {machine}=await repoImport("config/machines.mjs")
const {default:senseCatalog}=await repoImport("HousebotConversation/sense-tools.cjs")
const {opticalService}=await repoImport("messages/camera-sync.mjs")
import {startHousebotPublisher} from './housebot-publisher.intercom-integrated.candidate.mjs'
import {createLocalHousebotProvider} from './housebot-provider.mjs'
import {join} from 'node:path'
import {mkdir,writeFile,rename} from 'node:fs/promises'
import {createCameraStreamProvider} from './camera-stream-provider.mjs'
import {createRoomAssetProvider} from './room-asset-provider.mjs'
import {createPairAuthority,startPairingLoopback} from './housebot-pairing.mjs'
import {setTimeout as delay} from 'node:timers/promises'
import {readFileSync} from 'node:fs'
import {createIntercomHostBridge} from '../livekit-transport-stage/intercom-host-bridge.integrated-candidate.mjs'
import {createOwnerIntercomProvider} from '../livekit-transport-stage/intercom-owner-provider.candidate.mjs'
import {createGuestOwnerRequester} from './guest-owner-requester.mjs'
// Separate owner-local process. Do not start until deployed hub has the tested lane.
if(!process.argv.includes('--approved-housebot-publisher'))throw Error('Explicit operator activation required')
const root=join(process.env.LOCALAPPDATA,'OrbitLocal'),base=machine.hubOrigin,post=link(base)
const media=createCameraStreamProvider({ffmpeg:process.env.HOUSEBOT_FFMPEG,enabled:process.env.HOUSEBOT_LOCAL_RTSP==='1'})
const assets=createRoomAssetProvider({state:process.env.TH_HOUSEBOT_STATE||resolvePath(repoRoot,'Housebot','state')})
const baseProvide=createLocalHousebotProvider({media,assets,agentCatalog:async()=>senseCatalog.senseTools.map(x=>({name:x.function.name,description:x.function.description}))})
const status=phase=>void writeFile(join(process.env.TH_HOUSEBOT_STATE||resolvePath(repoRoot,'Housebot','state'),'housebot-app-publisher.json'),JSON.stringify({phase,at:Date.now(),pid:process.pid,mediaEnabled:process.env.HOUSEBOT_LOCAL_RTSP==='1'})).catch(()=>{})
let ownerCode=null,seq=0;const authority=createPairAuthority({file:join(root,'housebot-pairing.json'),origin:base,owner:()=>ownerCode});const pairing=startPairingLoopback(authority);const optical=opticalService();let stop=false,pub=null;function close(){stop=true;pub?.close();pairing.close();optical.end()}process.once('SIGTERM',close);process.once('SIGINT',close)
let intercom=null,intercomBridge=null,intercomReconcile=null;
while(!stop){
 try{const desk=await loadDesk(root);if(!desk)throw Error('No existing pair');const peer=await post('status',{},desk.token)
 if(!peer.paired||!peer.code||!peer.pk)throw Error('No existing pair')
 ownerCode=peer.code;const keys=await channel(desk,peer.pk,'pc',peer.code),viewers=new Map()
 const viewerKeys=async id=>{const grant=await authority.lookup(id);if(!grant)return null;if(!viewers.has(id))viewers.set(id,await channel(desk,grant.pk,'pc',id));return viewers.get(id)}

 if(process.argv.includes('--approved-housebot-intercom-owner')){
  const ic=JSON.parse(readFileSync(join(root,'intercom-host.json'),'utf8'));
  if(ic.enabled!==true||typeof ic.tokenFile!=='string'||typeof ic.endpoint!=='string'||!Array.isArray(ic.ownerViewerIds))throw Error('Explicit intercom configuration required');
  const ownerRpc=async(path,data)=>{const r=await fetch(base+'/v1/housebot-guest/'+path,{method:'POST',headers:{'Content-Type':'application/json','Origin':base,'x-th-key':desk.token},body:JSON.stringify({...data,device:peer.code}),signal:AbortSignal.timeout(7000),redirect:'error'});if(!r.ok)throw Error('Intercom owner RPC unavailable');const x=await r.json();if(!x.ok)throw Error('Intercom owner request rejected');return x.result};
  const selectMic=async id=>{const m=JSON.parse(readFileSync(join(root,'intercom-host-mic-status.json'),'utf8'));if(!m.ready||Date.now()-m.at>2500||id!==null&&id!==m.id||!Number.isSafeInteger(m.generation))throw Error('Current room mic unavailable');return {id:m.id,generation:m.generation,label:m.label}};
  intercomBridge=createIntercomHostBridge({endpoint:ic.endpoint,token:readFileSync(ic.tokenFile,'utf8').trim(),authorizeOwner:async id=>id===peer.code,verifyAdmission:async(id,a)=>(await ownerRpc('owner-real-intercom-list',{})).some(x=>x.state==='accepted'&&x.sessionId===a.sessionId&&x.epoch===a.epoch)});
  await intercomBridge.listen();
  intercom=createOwnerIntercomProvider({bridge:intercomBridge,ownerRpc,selectMic,consoleOutput:ctx=>ic.consoleOutputs?.[ctx.viewerId??'original-owner']??null,authorizeViewer:async ctx=>ctx.viewerId==null||ic.ownerViewerIds.includes(ctx.viewerId)&&await authority.lookup(ctx.viewerId)?peer.code:null});
  intercomReconcile=setInterval(()=>void intercom?.reconcile(),1000);intercomReconcile.unref?.();
 }
 let received=0,responded=0,failed=0
 const opticalReceipt=async(op,result,error=false)=>{try{const dir=join(process.env.TH_HOUSEBOT_STATE||resolvePath(repoRoot,'Housebot','state'),'optical-sync');await mkdir(dir,{recursive:true});const dest=join(dir,'request-status.json'),tmp=dest+'.'+process.pid+'.tmp';await writeFile(tmp,JSON.stringify({schema:1,updatedAt:Date.now(),pid:process.pid,received,responded,failed,op,hasReply:!!result,error:!!error,cameras:(result?.cameras||[]).map(c=>({id:c.id,ready:c.ready,recognitionCount:c.recognitionCount??0,matched:c.count??0,measured:!!c.fit,reason:c.reason}))}));await rename(tmp,dest)}catch{}}
 const guestOwner=createGuestOwnerRequester({origin:base,ownerCode:peer.code,desktopToken:desk.token,authority,activeOwner:()=>ownerCode});
 const provide=async(request,ctx)=>{if(guestOwner.handles(request.op))return guestOwner.request(request,ctx);if(request.op.startsWith('intercom.owner.')){if(!intercom)throw Error('Intercom disabled');return intercom.provide(request,ctx)}if(request.op!=='camera.sync')return baseProvide(request);received++;let op='invalid',result=null;try{const box=request.input?.box,device=ctx.viewerId??peer.code;if(!box||box.device!==device||box.from!=='phone')throw Error('Invalid optical envelope');const msg=await ctx.reader.open(box);op=['open','run','close'].includes(msg.op)?msg.op:'invalid';await optical.receive({...box,seq:++seq,at:Date.now()},msg,ctx.reader,device,ctx.active,async answer=>{result=answer});if(result)responded++;await opticalReceipt(op,result);return {result}}catch(e){failed++;await opticalReceipt(op,null,true);throw e}}
 pub=await startHousebotPublisher({url:base.replace(/^http/,'ws')+'/realtime/v1?lane=housebot',ticket:()=>post('socket-ticket',{device:peer.code},desk.token),keys,provide,admit:input=>authority.admit(input,desk.pk),viewerKeys,onState:status})
 await pub.closed;clearInterval(intercomReconcile);intercom?.close();await intercomBridge?.close();intercom=null;intercomBridge=null;ownerCode=null;optical.end();media.closeAll();pub=null
 }catch{clearInterval(intercomReconcile);intercom?.close();await intercomBridge?.close().catch(()=>{});intercom=null;intercomBridge=null;ownerCode=null;optical.end();status('unavailable');pub?.close();media.closeAll();pub=null}if(!stop)await delay(3000)
}




