import {readFile,writeFile,rename,mkdir,unlink} from 'node:fs/promises'
import {join} from 'node:path'
import {randomUUID} from 'node:crypto'
const root=()=>process.env.LOCALAPPDATA&&join(process.env.LOCALAPPDATA,'OrbitLocal')
const name='kiosk3d-generation-progress.json'
const idPattern=/^run-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/
const activePhases=new Set(['neutrino','shape-sample','shape-decode','orthographic','ming-viewset','viewset-review','background-mask','hunyuan2mv','hunyuan-2mv','ming-primary','ming-opposite','mlx-shape','mlx-paint','turntable','holding-current-display'])
const max=900000
const validTime=x=>Number.isSafeInteger(x)&&x>0
export function projectProgress(input){
 if(!input||typeof input!=='object'||Array.isArray(input)||typeof input.phase!=='string'||!/^[a-z][a-z0-9-]{0,60}$/.test(input.phase)||!validTime(input.observedAt))throw Error('Invalid generation progress')
 const active=activePhases.has(input.phase)
 if(active&&(!idPattern.test(input.id||'')||!validTime(input.phaseAt)))throw Error('Invalid active generation')
 const value={phase:input.phase,active,observedAt:input.observedAt}
 if(validTime(input.phaseAt)&&input.phaseAt<=input.observedAt)value.phaseAt=input.phaseAt
 if(idPattern.test(input.id||''))value.id=input.id
 if(validTime(input.startedAt)&&input.startedAt<=input.observedAt)value.startedAt=input.startedAt
 if(active&&typeof input.name==='string'&&input.name.trim())value.name=input.name.trim().slice(0,160)
 if(input.generationVersion==='image-first-mlx-pbr-v1')value.generationVersion=input.generationVersion
 if(active&&input.phase==='neutrino'&&[1,2].includes(input.turn))value.turn=input.turn
 const m=input.measured
 if(active&&m&&['steps','evaluations'].includes(m.unit)&&Number.isSafeInteger(m.current)&&Number.isSafeInteger(m.total)&&m.current>=0&&m.total>0&&m.current<=m.total)value.measured={current:m.current,total:m.total,unit:m.unit}
 if(active&&input.previews&&typeof input.previews==='object'){
  const previews={}
  for(const key of ['shape','paint','render']){
   const v=input.previews[key]
   if(typeof v!=='string'||v.length>270000||!/^[A-Za-z0-9+/]+={0,2}$/.test(v))continue
   const b=Buffer.from(v,'base64')
   if(b.length<4||b[0]!==255||b[1]!==216||b.at(-2)!==255||b.at(-1)!==217||b.toString('base64')!==v)continue
   previews[key]=v
  }
  if(Object.keys(previews).length)value.previews=previews
 }
 return value
}
export function kiosk3dProgressFiles(dir=root(),clock=Date.now){
 const file=dir&&join(dir,name)
 return {
  async read(){
   if(!file)return {available:false}
   try{const row=JSON.parse(await readFile(file,'utf8'));const value=projectProgress(row);const age=clock()-row.receivedAt
    if(!Number.isSafeInteger(row.receivedAt)||age<0)return {available:false}
    return {...value,available:true,receivedAt:row.receivedAt,stale:age>20000}
   }catch{return {available:false}}
  },
  async record(input){
   if(!file)throw Error('Progress store unavailable')
   const value=projectProgress(input);await mkdir(dir,{recursive:true})
   const temp=file+'.'+randomUUID()+'.tmp'
   try{await writeFile(temp,JSON.stringify({...value,receivedAt:clock()})+'\n',{flag:'wx',mode:0o600});await rename(temp,file)}
   finally{await unlink(temp).catch(e=>{if(e.code!=='ENOENT')throw e})}
   return {ok:true}
  }
 }
}
export async function handleKiosk3DProgress(req,reply,store=kiosk3dProgressFiles()){
 if(req.url!=='/kiosk3d_archive/progress')return false
 if(req.method!=='POST'||req.headers['content-type']!=='application/json'){reply(405,{error:'Invalid progress method'});return true}
 const size=Number(req.headers['content-length'])
 if(!Number.isSafeInteger(size)||size<1||size>max){reply(413,{error:'Invalid progress size'});return true}
 try{let count=0;const chunks=[];for await(const chunk of req){count+=chunk.length;if(count>size||count>max)throw Error();chunks.push(chunk)}if(count!==size)throw Error()
  reply(200,await store.record(JSON.parse(Buffer.concat(chunks).toString('utf8'))))
 }catch{reply(422,{error:'Invalid progress snapshot'})}
 return true
}
