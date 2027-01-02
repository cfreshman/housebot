// Disposable portable guest build and real owner-gate route check. All credentials,
// capability names and pair rows are generated; no real grant, device, or media.
import assert from 'node:assert/strict'
import {mkdtemp,readFile,writeFile,mkdir,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash,randomBytes} from 'node:crypto'
import {createServer} from 'node:net'
import {spawn,spawnSync} from 'node:child_process'
import {DatabaseSync} from 'node:sqlite'
const root=fileURLToPath(new URL('../',import.meta.url)),up=fileURLToPath(new URL('../modules/guest/owner-release/server/',import.meta.url))
const tmp=await mkdtemp(join(tmpdir(),'housebot-portable-guest-')),publicDir=join(tmp,'public'),state=join(tmp,'state'),pair=join(tmp,'pair.sqlite'),descriptor=join(tmp,'desktop.json'),caps=join(tmp,'caps.json')
const digest=b=>createHash('sha256').update(b).digest('hex'),owner='neutral-owner',origin='https://home.example.invalid'
let child
try{
 const build=spawnSync(process.execPath,[join(root,'tools/guest-ui.mjs'),'--portable',publicDir,'2027.01.01.1'],{cwd:root,encoding:'utf8',windowsHide:true});assert.equal(build.status,0,build.stderr);const manifest=JSON.parse(await readFile(join(publicDir,'guest-static.json'),'utf8'));assert.equal(manifest.kind,'portable-guest-public-source');assert.equal(manifest.receipts.length,16)
 for(const r of manifest.receipts){const b=await readFile(join(publicDir,r.path));assert.equal(b.length,r.bytes);assert.equal(digest(b),r.sha256)}
 const original=await readFile(join(up,'public/housebot/guest/guest.mjs'));assert.deepEqual(await readFile(join(publicDir,'housebot/guest/guest.mjs')),original);assert.deepEqual(await readFile(join(publicDir,'housebot/guest/guest-feed-overlay.mjs')),await readFile(join(up,'public/housebot/guest/guest-feed-overlay.mjs')));assert.deepEqual(await readFile(join(publicDir,'housebot/housebot-sun-304.js')),await readFile(join(root,'packages/ui/housebot-sun-304.js')))
 const token=randomBytes(32).toString('base64url'),db=new DatabaseSync(pair);db.exec('CREATE TABLE peer(id INTEGER PRIMARY KEY,code TEXT)');db.prepare('INSERT INTO peer VALUES(1,?)').run(owner);db.close();await mkdir(state);await writeFile(descriptor,JSON.stringify({hash:createHash('sha256').update(token).digest('base64url')}));await writeFile(caps,JSON.stringify([{op:'map.live.read',resource:'neutral-room',label:'Neutral room'},{op:'camera.live.read',resource:'neutral-camera',label:'Neutral camera'}]))
 const sock=createServer();await new Promise(ok=>sock.listen(0,'127.0.0.1',ok));const port=sock.address().port;await new Promise(ok=>sock.close(ok));const url='http://127.0.0.1:'+port
 child=spawn(process.execPath,[join(up,'fixture-server.mjs')],{env:{...process.env,GUEST_ORIGIN:origin,GUEST_PORT:String(port),GUEST_STATE:state,PAIR_DB:pair,PAIR_DESCRIPTOR:descriptor,GUEST_CAPABILITIES_FILE:caps,GUEST_PUBLIC_DIR:publicDir},windowsHide:true,stdio:['ignore','pipe','pipe']});await new Promise((ok,no)=>{let buf='';const timer=setTimeout(()=>no(Error('Portable guest server not ready')),12000);child.stdout.on('data',q=>{buf+=q;if(buf.includes('listening locally')){clearTimeout(timer);ok()}});child.once('error',e=>{clearTimeout(timer);no(e)});child.once('exit',n=>{clearTimeout(timer);no(Error('Guest server exited '+n))})})
 for(const a of manifest.receipts){const res=await fetch(url+'/'+a.path);assert.equal(res.status,200);assert.equal(digest(Buffer.from(await res.arrayBuffer())),a.sha256);assert.equal(res.headers.get('cache-control'),'private, no-store')}
 const guest=await fetch(url+'/housebot/guest/');assert.equal(guest.status,200);assert.ok((await guest.text()).includes('housebot guest'));assert.ok(guest.headers.get('content-security-policy').includes("base-uri 'none'"));assert.equal((await fetch(url+'/guest-static.json')).status,404);assert.equal((await fetch(url+'/capabilities.json')).status,404)
 const post=(route,m,key,from=origin)=>fetch(url+'/v1/housebot-guest/'+route,{method:'POST',headers:{origin:from,'content-type':'application/json',...(key?{'x-th-key':key}:{})},body:JSON.stringify(m)})
 assert.equal((await post('owner-preset-list',{device:owner})).status,403);assert.equal((await post('owner-preset-list',{device:'different-owner'},token)).status,403);assert.equal((await post('owner-preset-list',{device:owner},token,'https://wrong.example.invalid')).status,403)
 const result=await post('owner-preset-list',{device:owner},token);assert.equal(result.status,200);const list=(await result.json()).result;assert.deepEqual(list.map(x=>x.id),['full-trust','full-caller','audio-caller','video-caller']);assert.deepEqual(list[0].capabilities.map(x=>x.resource),['neutral-room','neutral-camera']);assert.equal(list[0].available,true);assert.equal(list[0].intercomAvailable,false);assert(list.slice(1).every(x=>x.available===false&&x.intercomAvailable===false));assert.equal(list[1].readPolicy,'accepted-call-only');assert.equal(list[2].readPolicy,'none');assert.equal(list[3].readPolicy,'accepted-call-only')
 const blocked=await post('real-read-challenge',{grantId:'not-a-grant',op:'map.live.read',resource:'neutral-room',action:'map',recipientKey:{kty:'EC',crv:'P-256',x:'a'.repeat(43),y:'b'.repeat(43)}});assert.equal(blocked.status,403)
 const guestDb=new DatabaseSync(join(state,'guests.sqlite'),{readOnly:true});assert.equal(guestDb.prepare('SELECT count(*) n FROM guest').get().n,0);assert.equal(guestDb.prepare('SELECT count(*) n FROM invite').get().n,0);guestDb.close()
 console.log('PASS portable 16 asset build and exact served bytes, same-origin existing owner authentication, configured real read caps, unauthorized access denied, zero invitations/grants')
} finally {if(child){child.kill();await new Promise(ok=>child.once('close',ok))}await rm(tmp,{recursive:true,force:true})}
