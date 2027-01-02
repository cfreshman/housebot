// Apply only the reviewed existing scanner leaf. Historic generation 289 remains unchanged.
import {createHash} from 'node:crypto'
import {readFileSync,writeFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {fileURLToPath} from 'node:url'
const sha=b=>createHash('sha256').update(b).digest('hex')
const before='5ee5b0ca661a0c08b0e587f4670e1f5b0d0237703432334b86a68c92a211ddf7'
const after='a3e18fe1e4e6eab660b48685f2674cf2e9d06c1180a8dcb7ed9abf84110b3a38'
const helper=readFileSync(new URL('./ui-releases/scanner-timing/room-capture-timing-provenance.mjs',import.meta.url))
export function timingScanner(body){
 if(sha(body)!==before)throw Error('Review exact existing scanner preimage')
 let s=body.toString('utf8')
 const one=(a,b)=>{if(s.split(a).length!==2)throw Error('Review scanner timing integration anchor');s=s.replace(a,b)}
 one("const log=(type,data={})=>{if(writing)events.push([type,mono(),data])}","let stopTimingMotion=()=>{}\n const log=(type,data={})=>{if(writing)events.push([type,mono(),data])}")
 for(const a of ["recording=false;$('speakerStatus')","writing=false;recording=false;interruptionWindow","writing=false;recording=false;\n","{interrupted:false});recording=false;"])
  one(a,a.replace('recording=false;','recording=false;stopTimingMotion();'))
 one("screenAngle:screen.orientation?.angle??window.orientation,pose:null})","screenAngle:screen.orientation?.angle??window.orientation,pose:null,timingCapabilities:scanTimingCapabilities()})")
 one("rec.start(1000);recording=true;signal.start();","rec.start(1000);recording=true;signal.start();\n     if(useMotion)stopTimingMotion=observeGrantedMotion({signal:abort.signal,active:()=>recording&&writing&&!closing&&!discarding&&!interrupting,log})")
 const result=Buffer.concat([helper,Buffer.from('\n'+s)])
 if(sha(result)!==after)throw Error('Review exact scanner output')
 return result
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const [input,output]=process.argv.slice(2);if(!input||!output)throw Error('Provide existing scanner file and fresh candidate output path')
 writeFileSync(output,timingScanner(readFileSync(input)),{flag:'wx'})
}
