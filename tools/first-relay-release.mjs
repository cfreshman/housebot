// Prepare a first private original relay release using the existing credential,
// receiver-signature, static stamp and hub build contracts. No server is started.
import {readFileSync,writeFileSync,existsSync,statSync} from 'node:fs'
import {join,resolve,isAbsolute} from 'node:path'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {createRequire} from 'node:module'
import {parseArgs} from 'node:util'
import {createHash} from 'node:crypto'
const sha=bytes=>createHash('sha256').update(bytes).digest('hex')
const load=p=>import(pathToFileURL(p))
function firstInputs({assembly,dependencyRoot,origin}){
 const root=resolve(assembly),base=join(root,'turtle-hares'),site=join(base,'messages/site')
 if(!statSync(join(root,'assembly.json')).isFile())throw Error('Build a new private unified assembly first.')
 const expectedOrigin=new URL(origin);if(expectedOrigin.origin!==origin||expectedOrigin.protocol!=='https:'&&!(expectedOrigin.protocol==='http:'&&['localhost','127.0.0.1'].includes(expectedOrigin.hostname)))throw Error('Use the exact HTTPS origin or a local trial origin.')
 const generated=['deployment.local.json','worker/desktop.json','public/release.json','public/receiver.json','public/turtle-hares-worker.mjs','public/connector.sha256']
 for(const name of generated)if(existsSync(join(site,name)))throw Error('This is not a first release; use the existing release workflow for '+name+'.')
 const deps=resolve(dependencyRoot||base),esbuild=createRequire(join(deps,'messages/site/package.json'))('esbuild')
 return {base,site,generated,deps,esbuild}
}
export async function prepareFirstRelay({assembly,dependencyRoot,origin,descriptor,signer}){
 const {base,site,generated,deps,esbuild}=firstInputs({assembly,dependencyRoot,origin})
 if(!/^B[\w-]{86}$/.test(descriptor?.pk||'')||!/^[\w-]{43}$/.test(descriptor?.hash||'')||typeof descriptor?.vapid!=='string'||!descriptor.vapid)throw Error('Existing desktop identity bootstrap did not supply its public descriptor.')
 const {checkRelease}=await load(join(base,'messages/receiver-updates.mjs')),{buildHub}=await load(join(base,'hub/build.mjs')),{inspectStaticRelease}=await load(join(base,'messages/static-release.mjs'))
 const app=readFileSync(join(site,'public/app.mjs'),'utf8'),shell=readFileSync(join(site,'shell.html'),'utf8')
 const matches=[...app.matchAll(/\bconst release=['"](\d{4}\.\d{2}\.\d{2}\.\d+)['"]/g)];if(matches.length!==1)throw Error('Source does not declare one initial release version.')
 const version=matches[0][1],marker=JSON.stringify({version})+'\n'
 const receiver=esbuild.buildSync({absWorkingDir:site,entryPoints:['../board-worker.mjs'],bundle:true,platform:'node',target:'node22',format:'esm',write:false,define:{TURTLE_DESKTOP_KEY:JSON.stringify(descriptor.pk),TURTLE_UPDATE_KEY:JSON.stringify(signer.publicKey),TURTLE_VERSION:JSON.stringify(version),TURTLE_HUB_ORIGIN:JSON.stringify(origin)}}).outputFiles[0].contents
 const manifest=signer.manifest(version,receiver);checkRelease(manifest,signer.publicKey,receiver)
 const compiled=esbuild.buildSync({absWorkingDir:site,entryPoints:['worker/push-entry.js'],bundle:true,platform:'browser',target:'safari16',format:'iife',write:false}).outputFiles[0].text
 inspectStaticRelease({'public/app.mjs':app,'shell.html':shell,'public/worker.js':compiled,'public/release.json':marker})
 const contents={'deployment.local.json':JSON.stringify({origin})+'\n','worker/desktop.json':JSON.stringify({pk:descriptor.pk,hash:descriptor.hash,vapid:descriptor.vapid})+'\n','public/release.json':marker,'public/receiver.json':JSON.stringify(manifest)+'\n','public/turtle-hares-worker.mjs':receiver,'public/connector.sha256':sha(receiver)+'\n'}
 for(const name of generated)writeFileSync(join(site,name),contents[name],{flag:'wx',mode:0o600})
 const built=buildHub({root:base,dependencyRoot:deps});checkRelease(manifest,signer.publicKey,readFileSync(join(built.output,'site/public/turtle-hares-worker.mjs')))
 return {version,output:built.output,receiverBytes:receiver.length,signatureVerified:true,serverStarted:false}
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const {values:v}=parseArgs({options:{assembly:{type:'string'},origin:{type:'string'},'dependency-root':{type:'string'}}})
 if(!v.assembly||!v.origin||!isAbsolute(v.assembly))throw Error('Usage: node tools/first-relay-release.mjs --assembly ABSOLUTE_PRIVATE_STAGE --origin HTTPS_ORIGIN [--dependency-root ABSOLUTE_BUILD_DEPENDENCIES]')
 if(process.platform!=='win32'||!process.env.LOCALAPPDATA)throw Error('The existing signed relay uses Windows CurrentUser DPAPI. Run this step on the intended owner Windows account; portable enrollment/media does not need it.')
 firstInputs({assembly:v.assembly,dependencyRoot:v['dependency-root'],origin:v.origin})
 const base=join(resolve(v.assembly),'turtle-hares'),{loadDesk,loadPushKeys}=await load(join(base,'messages/credentials.mjs')),{signingKey}=await load(join(base,'messages/release-signing.mjs'))
 const privateRoot=join(process.env.LOCALAPPDATA,'OrbitLocal'),desk=await loadDesk(privateRoot,true),push=await loadPushKeys(privateRoot,true)
 console.log(JSON.stringify(await prepareFirstRelay({assembly:v.assembly,dependencyRoot:v['dependency-root'],origin:v.origin,descriptor:{pk:desk.pk,hash:desk.hash,vapid:push.publicKey},signer:signingKey()})))
}
