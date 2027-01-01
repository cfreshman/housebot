// Disposable test contexts. No installed owner record, pairing material or live guest is used.
import {join,resolve} from 'node:path'
import {spawnSync} from 'node:child_process'
import {pathToFileURL} from 'node:url'
import {readFileSync} from 'node:fs'
import {strict as assert} from 'node:assert'
import {load} from './fixtures/assembled.mjs'

const root=resolve(process.argv[2]),platform=join(root,'turtle-hares')
// A generated deployment override must drive both controller module formats.
// Capture only synthetic ping and status requests through the existing request hook.
delete process.env.HOUSEBOT_MACHINE_CONFIG
process.env.HOUSEBOT_CONTROLLER_PORT='47491'
const config=await import(pathToFileURL(join(platform,'config/machines.mjs')))
const {default:legacy}=await import(pathToFileURL(join(platform,'config/machines.cjs')))
assert.equal(config.machine,legacy)
assert.equal(legacy.controllerOrigin,'http://127.0.0.1:47491')
const {healthBridge}=await import(pathToFileURL(join(platform,'control/health.mjs')))
const calls=[]
const probe=healthBridge(async url=>{
 calls.push(url)
 return Response.json(calls.length===1?{key:'generated-fixture',app:'orbit-local-v1'}:{live:true})
})
assert.deepEqual(await probe('desktop_link_status'),{live:true})
assert.deepEqual(calls,['http://127.0.0.1:47491/api/ping','http://127.0.0.1:47491/api/bridge'])
console.log('PASS one non-default controller origin for ESM, CommonJS and the original health reader')
const tests=[
 ['Housebot/guest/owner-release','tests/test-owner-invite.mjs'],
 ['Housebot/guest/paired-browser-fullrate-integrated-stage','test-owner-browser-sdk-receiver.mjs'],
 ['Housebot/guest/paired-browser-fullrate-integrated-stage','test-paired-sensor-livekit-control.mjs']
]
for(const [dir,file] of tests){
 const r=spawnSync(process.execPath,['--test',file],{cwd:join(platform,dir),stdio:'inherit',windowsHide:true})
 if(r.status!==0)throw Error('Failed original fixture '+file)
}
const modules=await load(root)
for(const k of ['housebotLane','createPairAuthority','mapProjection','startHousebotPublisher'])assert.equal(typeof modules[k],'function')
const site=join(platform,'messages/site')
for(const [name,scope,file] of [['housebot','/housebot/','public/housebot/manifest.webmanifest'],['housebot harness','/','public/app.webmanifest']]){
 const manifest=JSON.parse(readFileSync(join(site,file)))
 assert.equal(manifest.name,name)
 assert.equal(manifest.scope,scope)
 for(const icon of manifest.icons)assert.equal(readFileSync(join(site,'public',icon.src)).readUInt32BE(16),Number(icon.sizes.split('x')[0]))
}
const capture=await import(pathToFileURL(join(root,'housebot/research/housebot-app-stage/room-capture-store.mjs')))
assert.equal(typeof capture.createRoomCaptureStore,'function')
console.log('Original guest, receiver, capture, owner and app identity checks passed.')
