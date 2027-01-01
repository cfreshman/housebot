// Reproduce the already-issued 293, 295 and 296 static asset deltas from exact prior bytes.
import {readFileSync,writeFileSync,mkdirSync,existsSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {join,resolve,dirname} from 'node:path'
import {fileURLToPath,pathToFileURL} from 'node:url'
const root=fileURLToPath(new URL('../',import.meta.url))
const sha=bytes=>createHash('sha256').update(bytes).digest('hex')
export function replayHarnessLayout(base,dest,version){
 if(![293,295,296].includes(version))throw Error('Use the exact reviewed release number')
 const rows=JSON.parse(readFileSync(join(root,'tools/ui-releases',String(version),'harness-layout.json'),'utf8'))
 if(existsSync(dest))throw Error('Use a new output directory')
 const checked=[]
 for(const [key,row] of Object.entries(rows)){
  const pre=readFileSync(join(base,key))
  if(sha(pre)!==row.before)throw Error('Unexpected prior asset '+key)
  let output=pre,last=pre.length
  for(const [start,end,text] of [...row.patches].reverse()){
   if(!Number.isInteger(start)||!Number.isInteger(end)||start<0||end<start||end>last)throw Error('Invalid patch span '+key)
   output=Buffer.concat([output.subarray(0,start),Buffer.from(text,'utf8'),output.subarray(end)]);last=start
  }
  if(sha(output)!==row.after)throw Error('Unexpected resulting asset '+key)
  checked.push([key,output])
 }
 mkdirSync(dest,{recursive:true})
 for(const [key,output] of checked){const p=join(dest,key);mkdirSync(dirname(p),{recursive:true});writeFileSync(p,output,{flag:'wx'})}
 return checked.map(([key])=>key)
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 const [base,dest,version]=process.argv.slice(2);console.log(JSON.stringify(replayHarnessLayout(resolve(base),resolve(dest),Number(version))))
}
