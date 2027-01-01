import test from 'node:test'
import assert from 'node:assert/strict'
import * as home from '../apps/housebot/client.mjs'
import * as harness from '../apps/harness/client.mjs'
import {fixture,host,microphone} from './fixtures/home.mjs'
import {hostId,sourceId} from '../services/enrollment/profile.mjs'
import {locator} from '../packages/enrollment/scanner.mjs'
import {identity,random} from '../packages/wire/identity.mjs'

async function phone(f,app){return app.connect(await f.ownerSession(app.name), f.origin)}
for(const [first,second] of [[home,harness],[harness,home]]) {
  test(first.name+' pairs camera-less microphone, '+second.name+' pairs harness host',async t=>{
    const f=await fixture(); t.after(()=>f.close())
    const records=[]
    for(const [surface,target] of [[first,microphone],[second,host]]){
      const a=await phone(f,surface)
      const display=await f.display(target)
      const id=locator(display.url,f.origin)
      assert.equal(id.length,43)
      assert.equal(display.url,f.origin+'/housebot/#device='+id)
      const pending=await a.inspect(display.url)
      assert.equal(pending.scope,target.scope)
      assert.equal(pending.status,'waiting')
      assert.deepEqual(await a.list(),records)
      assert.equal((await Promise.all([a.approve(pending),a.approve(pending)])).filter(x=>x.status==='approved').length,1)
      const device=await display.done
      assert.equal(device.name,target.name)
      assert.equal(device.location,target.location)
      const expected=target===host?'board':'microphone'
      assert.deepEqual(device.capabilities.map(c=>c.kind),[expected])
      const session=await display.reconnect()
      assert.equal(session.scope,target.scope)
      if(target===host)assert.ok(device.linkedId)
      else assert.equal(device.capabilities[0].sourceId,sourceId(session.viewerId,'microphone-main'))
      records.push(device)
      assert.equal(await display.repeat(),null)
      assert.equal((await a.approve(pending)).status,'unavailable')
      f.reload()
      const repeated=display.repeat()
      assert.equal((await a.approve(pending)).status,'unavailable')
      assert.equal(await repeated,null)
      assert.equal((await display.reconnect()).viewerId,session.viewerId)
      assert.equal((await f.read()).grants.length,1+records.length)
      for(const app of [home,harness])assert.deepEqual(await (await phone(f,app)).list(),records)
    }
    assert.equal(f.board.count(),1)
    const changed=await (await phone(f,first)).edit(records[0].id,{name:'North desk',location:'Loft'})
    f.reload()
    assert.deepEqual(await (await phone(f,second)).list(),[changed,records[1]])
    assert.equal(changed.id,records[0].id)
  })
}
test('existing sensor resumes with its original ID, label and location, no QR rescan',async t=>{
  const f=await fixture();t.after(()=>f.close())
  const auth=f.authority(), phoneIdentity=await identity()
  const old={type:'pair',flow:'display-v1',scope:microphone.scope,nonce:random(32),
    expiresAt:Date.now()+110000,pk:phoneIdentity.pk}
  const {hash}=await import('../packages/wire/identity.mjs')
  const id=await hash([old.pk,old.nonce,old.expiresAt].join('\n'))
  const answer=auth.admit(old,f.desk.pk)
  await auth.manageSensor('sensor.enroll.approve',{id},{active:()=>true})
  const grant=await answer
  const stable=hostId(grant.viewerId)
  const geometry={frameId:'fixture',generation:5,position:[1,2,3],verifiedBy:'fixture-registration'}
  f.legacy.set(stable,{label:'Side table',location:'East alcove',geometry})
  const before=await f.read()
  f.reload()
  assert.equal((await f.authority().admit({type:'resume',viewerId:grant.viewerId,credential:grant.credential},f.desk.pk)).pk,grant.pk)
  for(const app of [home,harness]) {
    const rows=await (await phone(f,app)).list()
    assert.equal(rows.length,1)
    assert.deepEqual([rows[0].id,rows[0].name,rows[0].location],[stable,'Side table','East alcove'])
    assert.deepEqual(rows[0].geometry,geometry)
  }
  assert.deepEqual(await f.read(),before)
  const owner=await phone(f,home)
  const changed=await owner.edit(stable,{name:'Mic',roomHint:'Upstairs'})
  assert.deepEqual(changed.geometry,geometry)
  assert.equal(changed.roomHint,'Upstairs')
  const edited=await f.authority().provide('devices.edit',{id:stable,name:'Mic',geometry:{frameId:'wrong'}},{active:()=>true})
  assert.deepEqual(edited.geometry,geometry)
})
test('wrong origin, wrong home, expired, legacy scope and non-owner approval leave grants unchanged',async t=>{
  const f=await fixture();t.after(()=>f.close())
  const a=await phone(f,home), s=await f.display(host)
  const before=await f.read(), req=await a.inspect(s.url)
  assert.equal((await a.inspect(s.url.replace('home.invalid','other.invalid'))).status,'wrong-code')
  assert.equal((await f.authority().manageSensor('sensor.enroll.approve',req,{active:()=>true})).status,'unavailable')
  const op='device.enroll.approve'
  await assert.rejects(f.authority().provide(op,req,{viewerId:'unregistered',active:()=>true}))
  f.home('other-home')
  assert.equal((await f.authority().provide(op,req,{active:()=>true})).status,'unavailable')
  f.home('sample-home')
  f.tick(120001)
  assert.equal((await a.approve(req)).status,'unavailable')
  assert.deepEqual(await f.read(),before)
  s.stop()
})
