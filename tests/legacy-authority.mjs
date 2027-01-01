import {createPairAuthority} from '../services/enrollment/housebot-pairing.mjs'
import {identity} from '../packages/wire/identity.mjs'
import {mkdtempSync,readFileSync,writeFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {resolve,join} from 'node:path'
import {createHash,randomBytes} from 'node:crypto'
import assert from 'node:assert/strict'
const temp=mkdtempSync(join(tmpdir(),'authority-')),file=join(temp,'paired.json')
let owner='fixture-one',now=Date.now()
const a=createPairAuthority({owner:()=>owner,origin:'https://fixture.invalid',file,now:()=>now}),pub=(await identity()).pk,pk=(await identity()).pk
const ownerCtx={active:()=>true},fresh=()=>({type:'pair',flow:'display-v1',scope:'housebot-sensor',expiresAt:now+120000,nonce:randomBytes(32).toString('base64url'),pk})
const id=v=>createHash('sha256').update([v.pk,v.nonce,v.expiresAt].join('\n')).digest('base64url')
const act=(v,c=ownerCtx)=>a.manageSensor('sensor.enroll.approve',{id:id(v)},c)
const grants=()=>JSON.parse(readFileSync(file)).grants
const cases=[]
try{
 const challenge=fresh()
 const old=await a.issue('create','generated-only')
 assert.equal(await a.admit({...challenge,scope:'housebot-app'},pub),null)
 assert.equal(await a.admit({...challenge,expiresAt:now+120001},pub),null)
 cases.push('sensor-only','two-minute-max')
 const waiting=a.admit(challenge,pub)
 assert.equal(grants().length,0)
 assert.equal((await a.manageSensor('sensor.enroll.inspect',{id:id(challenge)},ownerCtx)).status,'waiting');assert.equal(grants().length,0)
 cases.push('inspection-no-grant')
 await assert.rejects(()=>act(challenge,{active:()=>false}))
 await assert.rejects(()=>act(challenge,{active:()=>true,viewerId:'missing'}))
 const other=owner;owner='fixture-two';assert.equal((await act(challenge)).status,'unavailable');owner=other
 assert.equal((await act({...challenge,pk:(await identity()).pk})).status,'unavailable')
 assert.equal(grants().length,0);cases.push('offline-denied','unrecognized-viewer-denied','other-owner-denied','different-device-denied')
 const outcomes=await Promise.all([act(challenge),act(challenge)])
 assert.equal(outcomes.filter(r=>r.status==='approved').length,1)
 const grant=await waiting;assert.equal(grant.pk,pk);assert.equal(grants().length,1)
 assert.equal(await a.admit(challenge,pub),null)
 assert.equal(await a.admit({type:'pair',grant:id(challenge),scope:'housebot-sensor',pk},pub),null)
 assert.equal((await a.admit({type:'resume',credential:grant.credential,viewerId:grant.viewerId},pub)).pk,pk)
 cases.push('exactly-once','qr-not-a-credential','resume')
 const second=fresh();void a.admit(second,pub)
 await assert.rejects(()=>act(second,{active:()=>true,viewerId:grant.viewerId}));cases.push('sensor-cannot-approve')
 const orig=await a.admit({type:'pair',pk,grant:old.url.split('#pair=')[1]},pub)
 assert(orig.viewerId);cases.push('station-unaffected')
 now=second.expiresAt
 assert.equal((await act(second)).status,'unavailable');assert.equal(await a.admit(second,pub),null);assert.equal(grants().length,2);cases.push('expired-no-grant')
 console.log('Passed',cases.length)
}finally{rmSync(temp,{recursive:true,force:true})}
