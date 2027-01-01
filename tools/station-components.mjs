// Narrow release of the two owner Station projection modules. Use the native
// Station installer for merge, atomic activation, recovery and reload. The old
// commit ledger is read and archived as evidence, never reset or overwritten.
import {readFile,writeFile,mkdir,lstat,realpath,unlink,rename} from 'node:fs/promises'
import {createHash,randomUUID} from 'node:crypto'
import {execFileSync} from 'node:child_process'
import {join,resolve,dirname,basename} from 'node:path'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {parseArgs} from 'node:util'
import {setTimeout as wait} from 'node:timers/promises'
import assert from 'node:assert/strict'

const {values:arg,positionals:[op]}=parseArgs({allowPositionals:true,options:{
 platform:{type:'string'},stage:{type:'string'},candidate:{type:'string'},id:{type:'string'},pairing:{type:'boolean',default:false}}})
assert(['plan','inspect','apply','rollback'].includes(op))
const repo=fileURLToPath(new URL('..',import.meta.url))
const platform=await realpath(arg.platform),installation=await realpath(arg.stage)
const live=join(platform,'work/station-experimental')
const ledger=join(platform,'work/station-deploy')
const privateDir=join(dirname(installation),'station-releases')
const uiState=join(installation,'housebot','state')
const parts=arg.pairing?['station-housebot-pairing-route.mjs','station-housebot-pairing.mjs']:['station-housebot-read.mjs','station-housebot.mjs']
const digest=bytes=>createHash('sha256').update(bytes).digest('hex')
const json=async p=>JSON.parse(await readFile(p,'utf8'))
const save=async(p,value)=>writeFile(p,JSON.stringify(value,null,2)+'\n',{flag:'wx',mode:0o600})
const file=async path=>{
 const st=await lstat(path)
 assert(st.isFile()&&!st.isSymbolicLink()&&await realpath(path)===resolve(path),'Use the physical Station installation')
 return readFile(path)
}
const from=async folder=>new Map(await Promise.all(parts.map(async n=>[n,await file(join(folder,n))])))
const hashes=m=>Object.fromEntries([...m].map(([n,b])=>[n,digest(b)]))
const {mergeFiles,activate,healthy}=await import(pathToFileURL(join(platform,'Station/deploy.mjs')))
const {stationReload}=await import(pathToFileURL(join(platform,'Station/reload.mjs')))
const layout=await json(join(repo,'modules/layout.json'))
const id=op==='plan'?randomUUID():arg.id
assert(/^[\da-f-]{36}$/.test(id),'Use the plan id')
const dest=join(privateDir,id)
const info=join(dest,'plan.json')
const scheduled=operation=>execFileSync('powershell.exe',['-NoProfile','-NonInteractive','-File',
  join(platform,'Station/service.ps1'),'-Action',operation],{encoding:'utf8',windowsHide:true,
  env:{...process.env,TH_HOUSEBOT_STATE:uiState}})
async function oldSite(){
 const state=await json(join(ledger,'current.json'))
 const actual={}
 for(const name of Object.keys(state.files)){
  assert.equal(basename(name),name)
  actual[name]=digest(await file(join(live,name)))
 }
 return {state,actual,drift:Object.keys(actual).filter(n=>actual[n]!==state.files[n])}
}
async function verify(expected){
 const display=new Map([['index.html',await file(join(live,'index.html'))]])
 await healthy(18773,display)
 const client=arg.pairing?'station-housebot-pairing.mjs':'station-housebot.mjs'
 const served=await fetch('http://127.0.0.1:18773/'+client,{cache:'no-store',redirect:'error'})
 assert(served.ok)
 assert.equal(digest(Buffer.from(await served.arrayBuffer())),digest(expected.get(client)))
 const read=await fetch('http://127.0.0.1:18773/api/housebot',{cache:'no-store',redirect:'error'})
 assert(read.ok&&(await read.json()).available===true,'Station room API unavailable')
 if(arg.pairing){const pairing=await fetch('http://127.0.0.1:18773/api/housebot/pairing',{cache:'no-store',redirect:'error'});assert(pairing.ok&&typeof (await pairing.json()).configured==='boolean','Station pairing unavailable')}
 assert.deepEqual(hashes(await from(live)),hashes(expected))
}
const testCode=(folder)=>{for(const name of parts)execFileSync(process.execPath,['--check',join(folder,name)],{windowsHide:true})}
async function plan(){
 await mkdir(privateDir,{recursive:true})
 await mkdir(dest)
 const before=await from(live)
 const base=new Map(),next=new Map(),inputs={}
 const old=await oldSite()
 await save(join(dest,'incumbent.json'),old)
 for(const name of parts){
   const row=layout['T/Station/experimental/'+name]
   const raw=await file(join(platform,'Station','experimental',name))
   assert.equal(digest(raw),row.sha,'Original comparison input changed')
   const input=arg.candidate?join(resolve(arg.candidate),basename(row.file)):join(repo,row.file)
   const template=await file(input)
   inputs[name]={source:row.file,hash:digest(template)}
   let text=template.toString('utf8')
   const original=Array.from(raw.toString('utf8').replace(/^\uFEFF/,''))
   for(const binding of row.bindings||[]){
    text=text.replaceAll('__HB_'+binding.key+'__',()=>original.slice(binding.start,binding.start+binding.length).join(''))
   }
   assert(!text.includes('__HB_'),'Unexpected new deployment binding')
   base.set(name,raw)
   next.set(name,Buffer.from(text))
 }
 const merged=await mergeFiles(base,before,next,dest)
 for(const [name,m]of [['before',before],['after',merged]]){
  await mkdir(join(dest,name))
  for(const [n,b]of m)await writeFile(join(dest,name,n),b,{flag:'wx'})
 }
 testCode(join(dest,'after'))
 await verify(before)
 const record={id,pairing:arg.pairing,inputs,before:hashes(before),after:hashes(merged),ledger:digest(await file(join(ledger,'current.json'))),
  deployment:old.actual,drift:old.drift,reviewedRoot:live}
 await save(info,record)
 return record
}
async function perform(){
 const record=await json(info)
 assert.equal(record.reviewedRoot,live)
 assert.equal(Boolean(record.pairing),arg.pairing,'Plan scope mismatch')
 const back=op==='rollback'
 const previous=await from(join(dest,back?'after':'before')),target=await from(join(dest,back?'before':'after'))
 assert.deepEqual(hashes(previous),back?record.after:record.before)
 assert.deepEqual(hashes(target),back?record.before:record.after)
 testCode(join(dest,back?'before':'after'))
 assert.deepEqual(hashes(await from(live)),hashes(previous),'Installed target changed')
 const comparison=await oldSite()
 assert.equal(digest(await file(join(ledger,'current.json'))),record.ledger,'Station baseline changed')
 for(const name of Object.keys(comparison.actual)){
  if(!parts.includes(name))assert.equal(comparison.actual[name],record.deployment[name],'Concurrent Station edit '+name)
 }
 await verify(previous)
 if(op==='inspect')return record
 if(back)await file(join(dest,'active.json'))
 else for(const name of parts){
  const spec=record.inputs[name]
  assert.equal(digest(await file(join(repo,spec.source))),spec.hash,'Canonical source must match the reviewed candidate')
 }
 scheduled('Verify')
 const restart=async()=>{scheduled('Restart');restart.completed=true}
 restart.recover=async()=>scheduled('StartIfAbsent')
 const check=async expected=>{
  for(let i=0;i<30;i++){
    try{await verify(expected);return}catch(e){if(i===29)throw e;await wait(500)}
  }
 }
 await activate({dir:live,before:previous,after:target,restart,verify:check,
   reload:()=>stationReload(live),commit:()=>save(join(dest,back?'restored.json':'active.json'),
    {id,at:new Date().toISOString(),files:hashes(target),unrelated:record.drift.filter(n=>!parts.includes(n))})})
 return record
}
const lock=join(ledger,'deploy.lock')
if(op==='apply'||op==='rollback')await writeFile(lock,String(process.pid),{flag:'wx'})
try{
 const result=op==='plan'?await plan():await perform()
 console.log(JSON.stringify({operation:op,id,privatePlan:dest,preimages:result.before,targets:result.after,installedDifferences:result.drift.length}))
}finally{if(op==='apply'||op==='rollback')await unlink(lock)}
