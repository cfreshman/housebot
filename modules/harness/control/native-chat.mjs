import {desktopLabel} from './models.mjs'
import {spawn,execFile} from 'node:child_process'
import {createInterface} from 'node:readline'
import {promisify} from 'node:util'
import {join,dirname} from 'node:path'
import {existsSync} from 'node:fs'
import {desktopAddress} from './desktop-link.mjs'

// Only the desktop app may steer its active turn. The SDK client below never
// runs a model or loads the destination into a second host. Its own read-only
// setup thread supplies the executor identity required by the desktop MCP.
const exec=promisify(execFile)
const uuid=value=>typeof value==='string'&&/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(value)
const required=['list_threads','read_thread','send_message_to_thread']
// Separate transport budgets: the measured native send took 15s and a
// read-only catalogue under severe host load took 66s. No overlapping
// process-lifetime timer may kill a pending RPC before its own deadline.
export const nativeDeadlines=Object.freeze({connector:30000,setup:30000,catalogue:90000,receipt:90000})
const timingFields=['connectorMs','initializeMs','resumeMs','catalogueMs','sendMs','totalMs','attempts']
export function nativeTiming(value){
 const fields=Object.fromEntries(timingFields.filter(k=>Number.isSafeInteger(value?.[k])&&value[k]>=0).map(k=>[k,value[k]]))
 return Object.keys(fields).length?fields:undefined
}
export function connectorFailure(error){
 const rpcClass=error?.killed||error?.code==='ETIMEDOUT'?'timeout':['EPIPE','ECONNRESET','EAGAIN','EBUSY'].includes(error?.code)?'transport':undefined
 return Object.assign(Error('Desktop connector setup failed.'),{stage:'connector',...(rpcClass?{rpcClass}:{})})
}
async function connection(exe,pipe=desktopAddress()){
 if(!pipe)throw Error('Desktop connection is unavailable.')
 const {stdout}=await exec(exe,['mcp','get','codex_app','--json'],{windowsHide:true,timeout:nativeDeadlines.connector,maxBuffer:65536}).catch(error=>{throw connectorFailure(error)})
 const app=JSON.parse(stdout),t=app.transport
 // This transport has no way to verify a new thread's PC access before its first turn.
 const permitted=required
 if(app.name!=='codex_app'||app.disabled_reason||t?.type!=='stdio'||!/[\\/]openai-bundled[\\/]codex-app-tools[\\/]/i.test(t.cwd)
   ||!t.env_vars?.includes('CODEX_APP_TOOLS_PIPE_PATH')||permitted.some(k=>app.disabled_tools?.includes(k)||app.enabled_tools&&!app.enabled_tools.includes(k)))throw Error('Desktop app connector is unavailable.')
 const env={}
 const allowed=/^(APPDATA|LOCALAPPDATA|PROGRAMDATA|USERPROFILE|SYSTEMROOT|WINDIR|SYSTEMDRIVE|HOMEDRIVE|HOMEPATH|TEMP|TMP|PATH|PATHEXT|COMSPEC|PROGRAMFILES|PROGRAMFILES\(X86\)|PROCESSOR_ARCHITECTURE|LANG|USERNAME|COMPUTERNAME|CODEX_APP_TOOLS_PIPE_PATH|CODEX_MCP_NODE_PATH|CODEX_POWERSHELL_PATH|CODEX_BROWSER_USE_NODE_PATH|CODEX_ELECTRON_RESOURCES_PATH|CODEX_CLI_PATH|CODEX_APP_RUNTIME_CLI_PATH|XDG_CACHE_HOME|HOME)$/i
 for(const [k,v] of Object.entries(process.env))if(allowed.test(k))env[k]=v
 env.CODEX_APP_TOOLS_PIPE_PATH=pipe
 const packagedNode=join(dirname(exe),'cua_node','bin','node.exe')
 if(existsSync(packagedNode))env.CODEX_MCP_NODE_PATH=packagedNode
 const settings={command:t.command,cwd:t.cwd,args:t.args,env_vars:t.env_vars.filter(n=>allowed.test(n)),enabled:true,enabled_tools:permitted}
 const args=['app-server','--listen','stdio://','-c','mcp_servers.turtle_hares.enabled=false',...Object.entries(settings).flatMap(([k,v])=>['-c','mcp_servers.codex_app.'+k+'='+JSON.stringify(v)])]
 const child=spawn(exe,args,{env,windowsHide:true,stdio:['pipe','pipe','ignore']})
 let serial=0
 const waiting=new Map()
 const send=msg=>child.stdin.write(JSON.stringify(msg)+'\n')
 const lines=createInterface({input:child.stdout})
 const fail=()=>{for(const reject of [...waiting.values()])reject({error:{message:'Desktop channel closed.'}})}
 child.on('error',fail);child.on('exit',fail);child.stdin.on('error',fail)
 lines.on('line',line=>{
  let packet
  try{packet=JSON.parse(line)}catch{return}
  if(packet.method&&packet.id!=null){
   send({id:packet.id,error:{code:-32601,message:'No interactive action is authorized by this transport.'}})
   return
  }
  waiting.get(packet.id)?.(packet)
 })
 function rpc(method,params,deadline=nativeDeadlines.setup){
  return new Promise((resolve,reject)=>{
   const id=++serial
   const timeout=setTimeout(()=>{waiting.delete(id);reject(Object.assign(Error(method+' timed out.'),{rpcClass:'timeout'}))},deadline)
   waiting.set(id,r=>{
     clearTimeout(timeout);waiting.delete(id)
     if(r.error){const msg=typeof r.error.message==='string'?r.error.message:'';const kind=msg==='Desktop channel closed.'?'transport':/busy|already|lock|in use|concurrent/i.test(msg)?'busy':/permission|denied|unauthorized/i.test(msg)?'permission':/not found|missing|does not exist/i.test(msg)?'missing':/invalid/i.test(msg)?'invalid':'other';reject(Object.assign(Error(method+' failed.'),{rpcCode:Number.isSafeInteger(r.error.code)?r.error.code:undefined,rpcClass:kind}))}else resolve(r.result)
   })
   send({id,method,params})
  })
 }
 const close=async()=>{
   lines.close()
   if(child.exitCode!==null||child.signalCode!==null)return
   await new Promise(done=>{
     const end=setTimeout(()=>{child.kill();done()},1800)
     child.once('exit',()=>{clearTimeout(end);done()})
     child.stdin.end()
   })
 }
 return {rpc,send,close}
}

export function activeThread(candidates,replyActor){
 // Standalone questions have no job receipt. Use a model match only if unique.
 if(replyActor){
   const matches=candidates.filter(t=>t?.model&&['idle','active'].includes(t.status?.type)&&desktopLabel(t.model).toLowerCase()===replyActor)
   if(matches.length===1)return matches[0]
 }
 return candidates.filter(t=>t?.status?.type==='active').sort((a,b)=>Number(b.updatedAt)-Number(a.updatedAt))[0]
}

// Only exact PC-configured UUIDs are retained; never use catalogue names or
// summaries to select a destination. History mode discovers cold registered threads.
export async function registeredThreadMetadata(ids,list){
 const wanted=new Set(ids),matched=new Map(),seen=new Set()
 let cursor
 do{
   const page=await list({source:'codex',mode:'history',limit:50,...(cursor?{cursor}:{})})
   for(const t of page.threads||[])if(wanted.has(t?.id)&&t.hostId==='local'&&t.kind==='codex')matched.set(t.id,{...t,status:typeof t.status==='string'?{type:t.status}:t.status})
   cursor=page.nextCursor
   if(cursor&&seen.has(cursor))throw Error('Desktop catalogue cursor repeated.')
   if(cursor)seen.add(cursor)
 }while(cursor&&matched.size<wanted.size)
 return ids.map(id=>matched.get(id)).filter(Boolean)
}

// A metadata probe must not contend with a delivery for the same read-only
// transport session. This mutex is confined to the connector lifetime. It
// never enqueues a model turn, keeps a prompt on disk or replays a send.
// An intermittent startup failure can occur while resuming the read-only
// transport. Retry only before the caller could have sent any message.
export async function resumeOnce(connect,use,{wait=ms=>new Promise(resolve=>setTimeout(resolve,ms)),now=Date.now}={}){
 const start=now(),delays=[350,700,1400];let entered=false
 for(let attempt=0;;attempt++){
   try{const result=await connect(chat=>{entered=true;return use(chat)});if(result?.nativeTiming)return {...result,nativeTiming:nativeTiming({...result.nativeTiming,attempts:attempt+1,totalMs:Math.max(0,Math.round(now()-start))})};return result}
   catch(e){
     // Only the already-authorized, read-only setup thread can be retried.
     // Once the callback is entered, even a thrown error may follow delivery.
     const historical=e.stage==='resume'&&e.message==='thread/resume failed.'&&!['permission','missing','invalid'].includes(e.rpcClass)
     // list_threads can return JSON-RPC Internal error before a selected chat
     // is available. Allow one fresh catalogue lookup even after a slow setup.
     const catalogueRetry=attempt===0&&e.stage==='list-threads'&&e.rpcClass==='other'&&e.rpcCode===-32603
     const transient=catalogueRetry||(['connector','initialize','resume','read-thread','list-threads'].includes(e.stage)&&(['timeout','transport','busy'].includes(e.rpcClass)||e.message==='Desktop app could not complete read_thread.'))
     // One fresh preflight after a real timeout is useful even when the first
     // read alone consumed the old retry window; retain the existing bounded
     // backoffs and never retry a permission/identity or potential send.
     if(entered||e.attempted||(!historical&&!transient)||attempt>=delays.length||((!transient||attempt>0)&&now()-start+delays[attempt]>15000)){if(e.nativeTiming)e.nativeTiming=nativeTiming({...e.nativeTiming,attempts:attempt+1,totalMs:Math.max(0,Math.round(now()-start))});throw e}
     await wait(delays[attempt])
   }
 }
}
const transports=new Map()
export async function withNativeChat(executable,setup,use,pipe){
 const id=setup.transportId
 const visit=()=>resumeOnce(fn=>visitNativeChat(executable,setup,fn,pipe),use)
 const active=(transports.get(id)||Promise.resolve()).then(visit,visit)
 transports.set(id,active)
 try{return await active}finally{if(transports.get(id)===active)transports.delete(id)}
}
async function visitNativeChat(executable,{threadId,transportId,activeOnly=false,autoThreadIds=[],replyActor},use,pipe){
 if(!uuid(threadId)||!uuid(transportId)||threadId===transportId)throw Error('Invalid desktop chat configuration.')
 const started=performance.now(),timing={};const measure=async(k,f)=>{const begin=performance.now();try{return await f()}finally{timing[k]=Math.round(performance.now()-begin);timing.totalMs=Math.round(performance.now()-started)}}
 const {rpc,send,close}=await measure('connectorMs',()=>connection(executable,pipe)).catch(error=>{error.stage='connector';error.nativeTiming=nativeTiming(timing);throw error})
 let stage='initialize'
 try{
   await measure('initializeMs',()=>rpc('initialize',{clientInfo:{name:'turtle_hares_phone',version:'1.0'},capabilities:{experimentalApi:true}}))
   send({method:'initialized',params:{}})
   stage='resume'
   const ctx=await measure('resumeMs',()=>rpc('thread/resume',{threadId:transportId,cwd:join(process.env.LOCALAPPDATA,'OrbitLocal','luna-test'),
     approvalPolicy:'never',sandbox:'read-only',initialTurnsPage:{limit:1,itemsView:'notLoaded'}}))
   if(ctx.thread?.id!==transportId||ctx.sandbox?.type!=='readOnly')throw Error('Expected a read-only transport.')
   async function tool(name,args){
    const response=await rpc('mcpServer/tool/call',{threadId:transportId,server:'codex_app',tool:name,arguments:name==='list_threads'?{hostId:'local',...args}:{hostId:'local',threadId,...args}},name==='send_message_to_thread'?nativeDeadlines.receipt:name==='list_threads'?nativeDeadlines.catalogue:nativeDeadlines.setup)
    if(response.isError)throw Error('Desktop app could not complete '+name+'.')
    return response.structuredContent??JSON.parse(response.content[0].text)
   }
   async function appTool(server,name,args={}){
    if(server!=='codex_apps'||!/^sites\./.test(name))throw Error('Unsupported app tool transport.')
    const response=await rpc('mcpServer/tool/call',{threadId:transportId,server,tool:name,arguments:args})
    if(response.isError)throw Error('Connected app could not complete '+name+'.')
    return response.structuredContent??JSON.parse(response.content[0].text)
   }
   // The native read_thread RPC can load a large active conversation even for
   // metadata-only callers. Admission needs only registered identity, model,
   // effort and status. Use the native paginated thread catalogue, not history.
   stage='list-threads'
   const ids=activeOnly?[...new Set([...autoThreadIds,threadId])].filter(id=>uuid(id)&&id!==transportId):[threadId]
   const candidates=await measure('catalogueMs',()=>registeredThreadMetadata(ids,args=>tool('list_threads',args)))
   const thread=activeOnly?activeThread(candidates,replyActor):candidates[0]
   if(!thread){if(activeOnly)return null;throw Error('Wrong desktop chat.')}
   threadId=thread.id
   async function models(){
     const entries=[]
     let cursor=null
     do{
       const page=await rpc('model/list',{includeHidden:false,limit:100,cursor})
       for(const m of page.data||[]){
         if(m.hidden||!m.model)continue
         entries.push({model:m.model,label:m.displayName,efforts:(m.supportedReasoningEfforts||[]).map(v=>v.reasoningEffort||v).filter(s=>typeof s==='string'),defaultThinking:m.defaultReasoningEffort})
       }
       cursor=page.nextCursor
     }while(cursor&&entries.length<500)
     return entries
   }
   stage='pre-admission'
   return await use({threadId,status:thread.status?.type,model:thread.model,thinking:thread.reasoningEffort,models,appTool,latestReply:()=>tool('read_thread',{includeTurns:true,includeOutputs:false,turnLimit:1,itemLimit:48,maxOutputCharsPerItem:6000}),send:async (prompt,preferences={})=>{
     stage='send'
     try{
       const result=await measure('sendMs',()=>tool('send_message_to_thread',{prompt,...preferences}))
       if(result.threadId!==threadId||!uuid(result.turnId))throw Error('Desktop did not confirm a turn.')
       return {threadId,turnId:result.turnId,nativeTiming:nativeTiming(timing)}
     }catch(error){error.attempted=true;error.stage='send';error.nativeTiming=nativeTiming(timing);throw error}
   }})
 }catch(error){error.stage??=stage;error.nativeTiming??=nativeTiming(timing);throw error}finally{await close()}
}
