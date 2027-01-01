// Verify the actual inputs of the existing hub builder without opening the
// installed signing keys, signed worker or desktop pairing descriptor.
import {join,resolve} from 'node:path'
import {createRequire} from 'node:module'
import {readFileSync,writeFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
const root=resolve(process.argv[2]),base=join(root,'turtle-hares')
const site=join(base,'messages','site')
const repo=fileURLToPath(new URL('..',import.meta.url))
const deploy=createRequire(join(resolve(process.env.HOUSEBOT_BUILD_DEPENDENCIES??site),'package.json'))
const esbuild=deploy('esbuild')
const results=[]
for(const [cwd,entry,platform] of [
 [site,'worker/chat.js','node'],[site,'worker/push-entry.js','browser'],[site,'public/app.mjs','browser'],
 [site,'public/housebot/app.mjs','browser'],[site,'public/housebot/sensor/app.mjs','browser'],
 [repo,'apps/housebot/app.mjs','browser'],[repo,'apps/device/app.mjs','browser'],[repo,'apps/harness/app.mjs','browser']
]){
 const vendor=join(site,'public/housebot/vendor')
 const built=await esbuild.build({entryPoints:[entry],absWorkingDir:cwd,platform,bundle:true,
  format:'esm',target:platform==='node'?'node24':'safari16',logLevel:'silent',write:false,metafile:true,
  plugins:[{name:'installed-assets',setup(b){
   b.onResolve({filter:/^\.[/]desktop\.json$/},()=>({path:'./desktop.json',external:true}))
   b.onResolve({filter:/^\/[a-zA-Z]/},a=>({path:join(site,'public',a.path.split('?')[0])}))
   b.onResolve({filter:/^three$/},()=>({path:join(vendor,'three.module.min.js')}))
   b.onResolve({filter:/^@sparkjsdev\/spark$/},()=>({path:join(vendor,'spark.module.min.js')}))
  }}]})
 const inputs=Object.keys(built.metafile.inputs).length
 if(inputs<2)throw Error('No dependencies linked for '+entry)
 results.push({entry,inputs,bytes:built.outputFiles[0].contents.length})
}
const status={compiled:results,release:false,desktopDescriptor:'external',signedReceiver:'not-opened'}
writeFileSync(join(root,'compile-check.json'),JSON.stringify(status,null,2))
console.log(JSON.stringify(status))
