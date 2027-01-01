import {mkdir,writeFile,readFile} from 'node:fs/promises'
import {resolve,join,relative,isAbsolute} from 'node:path'
import {fileURLToPath} from 'node:url'
import {parseArgs} from 'node:util'
import {identity,random} from '../packages/wire/identity.mjs'
import {createPairAuthority} from '../services/enrollment/housebot-pairing.mjs'
import {verifyMediaPython} from '../services/providers/browser.mjs'

const root=fileURLToPath(new URL('../',import.meta.url))
export async function initialize(folder,domain,port,mediaPython=null) {
 const dir=resolve(folder)
 const path=relative(root,dir)
 if(!isAbsolute(path)&&!path.startsWith('..'))throw Error('Choose a data directory outside the source tree')
 const url=new URL(domain)
 if(url.origin!==domain||!(url.protocol==='https:'||url.protocol==='http:'&&url.hostname==='127.0.0.1'))throw Error('Use an HTTPS origin or a local loopback origin without trailing slash')
 if(!Number.isInteger(port)||port<1||port>65535)throw Error('Choose an available local TCP port')
 const config={origin:domain,port,name:'My home',harness:false}
 if(mediaPython){
  verifyMediaPython(mediaPython)
  config.media={python:mediaPython,threads:1}
 }
 const desk=await identity(true)
 const data={owner:crypto.randomUUID(),issuer:random(32),pk:desk.pk,privateKey:await crypto.subtle.exportKey('jwk',desk.privateKey)}
 await mkdir(dir,{recursive:true,mode:0o700})
 const put=(name,value)=>writeFile(join(dir,name),JSON.stringify(value,null,2)+'\n',{mode:0o600,flag:'wx'})
 await put('home.json',config)
 await put('identity.json',data)
 const authority=createPairAuthority({owner:()=>data.owner,file:join(dir,'grants.json'),origin:domain})
 await authority.issue('create',data.issuer)
 return config
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const {values:v}=parseArgs({options:{data:{type:'string'},origin:{type:'string'},port:{type:'string'},'media-python':{type:'string'}}})
 if(!v.data||!v.origin||!v.port)throw Error('Use --data <new external directory> --origin <origin> --port <local port>')
 await initialize(v.data,v.origin,Number(v.port),v['media-python'])
 console.log('Initialized housebot. The local owner identity and grants are in the external data directory.')
}
