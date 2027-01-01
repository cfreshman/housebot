// Compile the staged programs without running entrypoints or touching operator state.
import {readFileSync,existsSync,statSync,writeFileSync} from 'node:fs'
import {SourceTextModule,Script} from 'node:vm'
import {builtinModules} from 'node:module'
import {resolve,dirname,relative,extname,join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {spawnSync} from 'node:child_process'
import {python} from './runtime.mjs'
const read=file=>readFileSync(file,'utf8').replace(/^\uFEFF/,'')
const repo=fileURLToPath(new URL('..',import.meta.url))
const root=resolve(process.argv[2])
const receipt=JSON.parse(read(join(root,'assembly.json')))
const layout=JSON.parse(read(join(repo,'modules/layout.json')))
const links=JSON.parse(read(join(repo,'modules/links.json')))
for(const [name,file] of Object.entries(links))layout[name]={...layout[file],observed:false}
const stage=k=>join(root,k[0]==='T'?'turtle-hares':'housebot',k.slice(2))
const map=new Map(Object.keys(receipt.files).map(k=>[stage(k),k]))
const errors=[],external=new Set(),missing=[],edges=new Map()
const builtins=new Set(builtinModules)
const args=Object.keys(receipt.files)
const runRoots=args.filter(k=>layout[k]?.observed)
runRoots.push(...['T/Station/experimental/preview-server.mjs','T/Station/runtime/server-v2.mjs','T/hub/server-entry.mjs','T/hub/build.mjs',
 'T/messages/site/public/housebot/app.mjs','T/messages/site/public/housebot/sensor/app.mjs',
 'T/messages/site/public/app.mjs','T/messages/site/worker/chat.js','H/research/ipad-sensor-stage/sensor-publisher-entry.mjs'])
let js=0
for(const k of args){
 const file=stage(k),ext=extname(file)
 if(!['.js','.mjs','.cjs'].includes(ext))continue
 const text=read(file)
 let imports=[]
 try{
  if(ext==='.cjs')new Script('(function(module,require,exports,__filename,__dirname){\n'+text.replace(/^#![^\n]*/,'')+'\n})',{filename:file})
  else{const m=new SourceTextModule(text,{identifier:file});imports=m.moduleRequests?.map(r=>r.specifier)??m.dependencySpecifiers}
  js++
 }catch(e){errors.push({path:k,problem:e.message.slice(0,180)});continue}
 const dynamic=[...text.matchAll(/\b(require|import)\s*\(\s*['"]([^'"\s]{1,255})['"]\s*\)/g)]
 edges.set(k,[])
 for(const [name,method] of [...imports.map(i=>[i,'import']),...dynamic.map(m=>[m[2],m[1]==='require'?'require':'dynamic'])]){
  const spec=name.split(/[?#]/)[0]
  if(!spec.startsWith('.')&&!spec.startsWith('file:///')){
   if(!spec.startsWith('node:')&&!spec.startsWith('/')&&!builtins.has(spec))external.add(spec)
   continue
  }
  if(spec.includes('node_modules/'))continue
  let target
  try{target=spec.startsWith('file:')?fileURLToPath(spec):resolve(dirname(file),spec)}catch{continue}
  if(!target.startsWith(root))continue
  const dest=[target,...(method==='require'?['.js','.json','.cjs','/index.js'].map(x=>target+x):[])].find(x=>existsSync(x)&&statSync(x).isFile())
  if(!dest)missing.push({path:k,method,dependency:relative(root,target).replaceAll('\\','/')})
  else if(map.has(dest))edges.get(k).push(map.get(dest))
 }
}
const walk=new Set(runRoots)
for(const k of walk)for(const target of edges.get(k)??[])walk.add(target)
const py=spawnSync(python,['-I','-B','-c',`import ast,json,sys,tokenize,pathlib
p=pathlib.Path(sys.argv[1])
n=0
bad=[]
for key in json.load(sys.stdin):
    if not key.endswith(('.py','.pyw')):continue
    src=p/('turtle-hares' if key[0]=='T' else 'housebot')/key[2:]
    try:
        with tokenize.open(src) as f:ast.parse(f.read(),str(src))
        n+=1
    except Exception as ex:bad.append({'path':key,'problem':getattr(ex,'msg',type(ex).__name__),'line':getattr(ex,'lineno',None)})
print(json.dumps([n,bad]))`,root],{input:JSON.stringify(args),encoding:'utf8',windowsHide:true})
if(py.status!==0)throw Error(py.stderr.slice(-300))
const [pyCount,bad]=JSON.parse(py.stdout)
errors.push(...bad)
const activeErrors=errors.filter(x=>walk.has(x.path))
// Standalone source verification does not mint signed versions or load real paired credentials.
const releaseInputs=new Set(['turtle-hares/messages/site/worker/desktop.json','turtle-hares/hub/site/chat-bundle.mjs'])
const activeMissing=missing.filter(x=>walk.has(x.path)&&!releaseInputs.has(x.dependency))
const pendingRelease=missing.filter(x=>walk.has(x.path)&&releaseInputs.has(x.dependency))
const diagnostics={js,python:pyCount,observed:args.filter(k=>layout[k]?.observed).length,activeGraph:walk.size,activeErrors,activeMissing,pendingRelease,errors,missing,externals:[...external].sort()}
writeFileSync(join(root,'validation.json'),JSON.stringify(diagnostics,null,2))
console.log(JSON.stringify({js,python:pyCount,observed:diagnostics.observed,activeGraph:walk.size,activeErrors:activeErrors.length,activeMissing:activeMissing.length,releaseInputs:pendingRelease.length,totalErrors:errors.length,missing:missing.length}))
if(activeErrors.length||activeMissing.length)process.exitCode=1
