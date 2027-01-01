// Disposable first relay build: original compiled receiver, new identity, real
// relay migrations and pairing, and the existing guest service bound to that
// relay's durable pair database. No real user, media, service or DNS is touched.
import assert from 'node:assert/strict'
import {mkdtemp,readFile,mkdir,writeFile,symlink,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {createHash,generateKeyPairSync,sign} from 'node:crypto'
import {spawn,spawnSync} from 'node:child_process'
import {createRequire} from 'node:module'
import {createServer} from 'node:net'
import {prepareFirstRelay} from '../tools/first-relay-release.mjs'
const root=fileURLToPath(new URL('../',import.meta.url)),deps=process.env.HOUSEBOT_BUILD_DEPENDENCIES
if(!deps)throw Error('Set HOUSEBOT_BUILD_DEPENDENCIES to the QA root containing messages/site/node_modules with esbuild, ws and web-push.')
const require=createRequire(join(resolve(deps),'messages/site/package.json')),push=require('web-push')
const folder=await mkdtemp(join(tmpdir(),'housebot-first-relay-')),assembly=join(folder,'assembly'),state=join(folder,'relay-state')
const load=p=>import(pathToFileURL(p)),port=async()=>{const s=createServer();await new Promise(ok=>s.listen(0,'127.0.0.1',ok));const p=s.address().port;await new Promise(ok=>s.close(ok));return p}
const py=process.env.PYTHON||(process.platform==='win32'?'python':'python3');let relay,guest
try{
 const assemble=spawnSync(py,['-B',join(root,'tools/assemble.py'),'build',assembly],{encoding:'utf8',cwd:root,windowsHide:true});assert.equal(assemble.status,0,assemble.stderr)
 const base=join(assembly,'turtle-hares'),ordinary=await load(join(base,'config/machines.mjs'));assert.deepEqual(ordinary.machine,require(join(base,'config/machines.cjs')));const {identity,hash,fingerprint}=await load(join(base,'messages/public/keys.mjs')),{canonical,checkRelease}=await load(join(base,'messages/receiver-updates.mjs')),{link,pending}=await load(join(base,'messages/link.mjs'))
 const desk=await identity(),phone=await identity(),{privateKey,publicKey}=generateKeyPairSync('ed25519'),descriptor={pk:desk.pk,hash:await hash(desk.token),vapid:push.generateVAPIDKeys().publicKey}
 const signer={publicKey:publicKey.export({type:'spki',format:'der'}).toString('base64url'),manifest(version,bytes){const m={product:'turtle-hares-receiver',version,size:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')};return {...m,signature:sign(null,canonical(m),privateKey).toString('base64url')}}}
 const relayPort=await port(),relayUrl='http://127.0.0.1:'+relayPort,origin='https://home.example.invalid',opts={assembly,dependencyRoot:deps,origin,descriptor,signer}
 const built=await prepareFirstRelay(opts);assert.equal(built.signatureVerified,true);assert.equal(built.serverStarted,false);await assert.rejects(prepareFirstRelay(opts),/not a first release/)
 const site=join(built.output,'site'),manifest=JSON.parse(await readFile(join(site,'public/receiver.json'),'utf8')),receiver=await readFile(join(site,'public/turtle-hares-worker.mjs'));checkRelease(manifest,signer.publicKey,receiver);await load(join(site,'public/turtle-hares-worker.mjs'));assert.throws(()=>checkRelease(manifest,signer.publicKey,Buffer.concat([receiver,Buffer.from('changed')])));
 // Do not install or mutate external dependencies; link the known QA node_modules
 // only inside this disposable build, where the original relay resolves ws.
 await symlink(join(resolve(deps),'messages/site/node_modules'),join(built.output,'node_modules'),process.platform==='win32'?'junction':'dir')
 const {createNodeApp}=await load(join(built.output,'node-app.mjs')),{chat}=await load(join(site,'chat-bundle.mjs'));await mkdir(state)
 const open=async()=>{relay=createNodeApp({worker:chat,desktopHash:descriptor.hash,siteDir:site,stateDir:state,origin});await new Promise(ok=>relay.server.listen(relayPort,'127.0.0.1',ok))}
 await open();console.log('First relay started');const post=link(relayUrl);assert.equal((await post('status',{},desk.token)).paired,false);assert.equal((await fetch(relayUrl+'/healthz')).status,200);assert.equal((await fetch(relayUrl+'/housebot/')).status,200);assert.equal((await fetch(relayUrl+'/connect/')).status,200)
 const ticket=await post('join',{pk:phone.pk,hash:await hash(phone.token)}),code=await fingerprint(desk.pk,phone.pk,await hash(phone.token));assert.equal(ticket.code,code);await post('approve',await pending(post,desk,code),desk.token);assert.equal((await post('status',{},desk.token)).paired,true);console.log('Original relay paired')
 await new Promise(ok=>{relay.server.once('close',ok);relay.close()});relay=null;await open();await new Promise(ok=>setTimeout(ok,200));assert.equal((await post('status',{},desk.token)).paired,true);console.log('Durable pair restarted')
 const guestPublic=join(folder,'guest-public'),guestState=join(folder,'guest-state'),caps=join(folder,'caps.json');await mkdir(guestState);await writeFile(caps,JSON.stringify([{op:'map.live.read',resource:'home-room',label:'Example room'}]))
 const gbuild=spawnSync(process.execPath,[join(root,'tools/guest-ui.mjs'),'--portable',guestPublic,'2027.01.01.1'],{cwd:root,encoding:'utf8',windowsHide:true});assert.equal(gbuild.status,0,gbuild.stderr)
 const gp=await port(),guestUrl='http://127.0.0.1:'+gp;guest=spawn(process.execPath,[join(root,'modules/guest/owner-release/server/fixture-server.mjs')],{env:{...process.env,GUEST_ORIGIN:origin,GUEST_PORT:String(gp),GUEST_STATE:guestState,PAIR_DB:join(state,'relay.sqlite'),PAIR_DESCRIPTOR:join(site,'worker/desktop.json'),GUEST_CAPABILITIES_FILE:caps,GUEST_PUBLIC_DIR:guestPublic},stdio:['ignore','pipe','pipe'],windowsHide:true})
 await new Promise((ok,no)=>{let out='';const timer=setTimeout(()=>no(Error('Guest not ready')),12000);guest.stderr.on('data',b=>console.error('Guest fixture:',String(b)));guest.stdout.on('data',b=>{out+=b;if(out.includes('listening locally')){clearTimeout(timer);ok()}});guest.once('exit',n=>{clearTimeout(timer);no(Error('Guest exited '+n))});guest.once('error',no)})
 assert.equal((await fetch(guestUrl+'/housebot/guest/')).status,200);console.log('Guest served')
 const rpc=async(route,input,owner=false,token=desk.token)=>fetch(guestUrl+'/v1/housebot-guest/'+route,{method:'POST',headers:{origin,'Content-Type':'application/json',...(owner?{'x-th-key':token}:{})},body:JSON.stringify(input)})
 assert.equal((await rpc('owner-preset-list',{device:code})).status,403);assert.equal((await rpc('owner-preset-list',{device:code},true,phone.token)).status,403);const presets=await (await rpc('owner-preset-list',{device:code},true)).json();assert.equal(presets.ok,true);assert.deepEqual(presets.result[0].capabilities,[{op:'map.live.read',resource:'home-room',label:'Example room'}]);assert.equal(presets.result[0].intercomAvailable,false)
 const invite=await (await rpc('owner-invite-preset',{device:code,name:'Example guest',preset:'full-trust',redeemWindowMs:60000,accessDurationMs:3600000},true)).json();assert.equal(invite.ok,true)
 const guestKey=generateKeyPairSync('ec',{namedCurve:'P-256'});const challenge=await (await rpc('claim-challenge',{secret:invite.result.secret,publicKey:guestKey.publicKey.export({format:'jwk'})})).json();assert.equal(challenge.ok,true);const signature=sign('sha256',Buffer.from(challenge.result.signingText),{key:guestKey.privateKey,dsaEncoding:'ieee-p1363'}).toString('base64url')
 const claim=await (await rpc('claim',{challengeId:challenge.result.challengeId,signature})).json();assert.equal(claim.ok,true);
 // Exercise the actual existing map projection and end-to-end encryption on a generated room only.
 const recipient=await crypto.subtle.generateKey({name:'ECDH',namedCurve:'P-256'},false,['deriveBits']),recipientKey=await crypto.subtle.exportKey('jwk',recipient.publicKey)
 const req=await (await rpc('real-read-challenge',{grantId:claim.result.grantId,op:'map.live.read',resource:'home-room',action:'map',recipientKey})).json();assert.equal(req.ok,true)
 const readProof=sign('sha256',Buffer.from(req.result.signingText),{key:guestKey.privateKey,dsaEncoding:'ieee-p1363'}).toString('base64url'),response=rpc('real-read',{challengeId:req.result.challengeId,signature:readProof})
 const poll=await (await rpc('owner-read-poll',{device:code},true)).json();assert.equal(poll.ok,true);assert.equal(poll.result.jobs.length,1)
 const {scopedReader,sealRead}=await load(join(root,'modules/guest/guest-progressive-map/real-reader.progressive-candidate.mjs'))
 const floor=[[[0,0,0],[3,0,0],[3,0,2],[0,0,2]]],reader=scopedReader({provider:async op=>{assert.equal(op.op,'room');return {available:true,at:new Date().toISOString(),room:{floor:{outlines:floor},walls:[],coordinateFrame:'generated neutral room'},cameras:[],trackedPositions:[]}},media:{close(){}}})
 const job=poll.result.jobs[0],data=await reader.call(job),encrypted=await sealRead(data,job.recipientKey,job.challengeId);reader.close();assert.equal((await rpc('owner-read-complete',{device:code,jobId:job.id,envelope:encrypted},true)).status,200)
 const returned=await (await response).json();assert.equal(returned.ok,true);const e=returned.result.envelope,peer=await crypto.subtle.importKey('jwk',e.publicKey,{name:'ECDH',namedCurve:'P-256'},false,[]),raw=await crypto.subtle.deriveBits({name:'ECDH',public:peer},recipient.privateKey,256),digest=await crypto.subtle.digest('SHA-256',raw),key=await crypto.subtle.importKey('raw',digest,'AES-GCM',false,['decrypt']);const plain=await crypto.subtle.decrypt({name:'AES-GCM',iv:Buffer.from(e.iv,'base64url'),additionalData:new TextEncoder().encode(req.result.challengeId),tagLength:128},key,Buffer.from(e.ciphertext,'base64url'));assert.deepEqual(JSON.parse(new TextDecoder().decode(plain)).floor,floor)
 assert.equal((await rpc('owner-revoke',{device:code,grantId:claim.result.grantId},true)).status,200);assert.equal((await rpc('challenge',{grantId:claim.result.grantId,op:'portal'})).status,403)
 console.log(JSON.stringify({verifiedSignedFirstRelease:true,signedReceiverImports:true,ordinaryConfigUnchanged:true,receiverBytes:receiver.length,ordinaryPairing:true,durableRestart:true,guestExistingOwnerGate:true,realSignedGuestClaimAndRevoke:true,encryptedGeneratedMapRoundtrip:true,mediaProvider:false,realDNS:false}))
}finally{if(guest){guest.kill();await new Promise(ok=>guest.once('close',ok))}if(relay)relay.close();await rm(folder,{recursive:true,force:true})}
