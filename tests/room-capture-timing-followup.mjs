import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {capture285} from '../tools/housebot-sun-capture-followup.mjs'
import {exactPatch} from '../tools/sensor-settings-followup.mjs'
import {timingScanner} from '../tools/room-capture-timing-followup.mjs'
const read=n=>readFileSync(new URL('../'+n,import.meta.url))
const json=n=>JSON.parse(read(n))
const sha=b=>createHash('sha256').update(b).digest('hex')
let scanner=read('modules/client-browser/public/housebot/room-capture.mjs').toString('utf8')
for(const v of [285,286,287,288]){
 const p=json('tools/ui-releases/'+v+'/capture-patches.json')
 scanner=capture285(scanner,Array.isArray(p)?p:p.capture)
}
const r=json('tools/ui-releases/289/patches.json').hub.find(x=>x.target==='public/housebot/room-capture-289.mjs')
assert.equal(sha(Buffer.from(scanner)),r.inputSha)
const historical=exactPatch(Buffer.from(scanner),r.edits)
assert.equal(sha(historical),r.after)
const latest=timingScanner(historical)
assert.equal(sha(latest),'a3e18fe1e4e6eab660b48685f2674cf2e9d06c1180a8dcb7ed9abf84110b3a38')
assert.throws(()=>timingScanner(Buffer.concat([historical,Buffer.from('changed')])))
assert.equal(sha(historical),'5ee5b0ca661a0c08b0e587f4670e1f5b0d0237703432334b86a68c92a211ddf7')
console.log('PASS historical scanner 285–289 exact generation, current scoped leaf exact, stale input rejection')
