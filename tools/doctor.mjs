import {pythonInfo} from './runtime.mjs'
import {existsSync,readFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {join} from 'node:path'
import {createHash} from 'node:crypto'
import {verifyMediaPython} from '../services/providers/browser.mjs'
const root=fileURLToPath(new URL('../',import.meta.url))
const checks=[]
function verify(name,run){
 try{const detail=run();checks.push({name,ok:true,detail})}
 catch(e){checks.push({name,ok:false,detail:e.message})}
}
verify('Node',()=>{
 if(Number(process.versions.node.split('.')[0])<24)throw Error('Install Node 24 or later.')
 return process.version+' · '+process.platform+' '+process.arch
})
verify('Python and SQLite',()=>{
 const {version,sqlite}=pythonInfo()
 const [major,minor]=version.split('.').map(Number)
 if(major!==3||minor<12)throw Error('Use Python 3.12 or a newer compatible Python 3 runtime.')
 return version+' · SQLite '+sqlite
})
verify('Release',()=>{
 const entries=Object.entries(JSON.parse(readFileSync(join(root,'tools/release.json'),'utf8')))
 const mismatches=entries.filter(([name,hash])=>{
  const file=join(root,name)
  return !existsSync(file)||createHash('sha256').update(readFileSync(file)).digest('hex')!==hash
 })
 if(mismatches.length)throw Error('Missing or changed release files: '+mismatches.map(([file])=>file).join(', '))
 return entries.length+' checked files'
})
verify('Apps',()=>{
 const has=file=>existsSync(join(root,file))
 if(!has('apps/housebot/app.mjs')||!has('apps/device/app.mjs'))throw Error('Home app or device client missing.')
 if(has('apps/harness/app.mjs')!==has('harness/workspace.mjs'))throw Error('Incomplete optional harness files.')
 return has('harness/workspace.mjs')?'housebot and optional housebot harness present':'housebot only'
})
const choice=process.argv.indexOf('--media-python')
if(choice!==-1)verify('Media and mapping',()=>{
 const exe=process.argv[choice+1]
 if(!exe||exe.startsWith('--'))throw Error('Supply the Python executable in the dedicated media environment.')
 return 'CPU COLMAP '+verifyMediaPython(exe)+' · PyAV, OpenCV, NumPy, SciPy and Pillow loaded'
})
const result={ready:checks.every(c=>c.ok),profile:choice===-1?'enrollment':'media',checks}
if(process.argv.includes('--json'))console.log(JSON.stringify(result))
else for(const c of checks)console.log((c.ok?'PASS ':'CHECK ')+c.name+' — '+c.detail)
if(!result.ready)process.exitCode=1
