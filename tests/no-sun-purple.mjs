import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {solarSource} from '../tools/housebot-sun-capture-followup.mjs'
const read=n=>readFileSync(new URL('../'+n,import.meta.url),'utf8')
const sha=b=>createHash('sha256').update(b).digest('hex')
const station=read('modules/station/experimental/generic/station-generic-solar.mjs')
const owner=solarSource(station,read('packages/ui/housebot-sun-299.js.in'))
const guest=read('packages/ui/housebot-sun-304.js')
assert.equal(sha(owner),'c2db4f012be58ef5ae33267469d31789dcbb852e0643247d0f4ca350d767e895')
assert.equal(sha(guest),'0166f13a01fd4a28a2128f55b85dce62d9bc309596d8d1c2ac25e128aabeb13a')
const undo=s=>s.replace('const tint=!enabled||','const tint=').replace("if(meta)meta.content=enabled?'#000000':purple","if(meta)meta.content=enabled?'#000000':tint||purple")
assert.equal(sha(undo(owner)),'2dfa20b33c2aa0fa1b48f93c72e18fd37b42823ddacc257b465182bb6b328a86')
assert.equal(sha(undo(guest)),'462d7bf6db2d9d6b417511823e2d5c8335cd97681d5baa42a2f67a436bfbe572')
const core=station.slice(station.indexOf('const solarBasePalette='),station.indexOf('function createSolarRenderer('))
const {solarThemeAngle}=Function(core+';return {solarThemeAngle}')()
function actualPaint(source,guest,purple){
 const fn=source.split('\n').find(x=>x.startsWith('function paintMode(){'))
 assert(fn)
 const attrs=new Set(),props=new Map(),meta={}
 const root={toggleAttribute(name,on){if(on)attrs.add(name);else attrs.delete(name)},style:{setProperty(k,v){props.set(k,v)},removeProperty(k){props.delete(k)}}}
 const paint=Function('root','meta','guest','purple','solarThemeAngle','enabled','selectedSolarTheme',fn+';paintMode()')
 return (enabled,theme)=>{paint(root,meta,guest,purple,solarThemeAngle,enabled,theme);return {attrs:[...attrs].sort(),props:[...props].sort(),meta:meta.content}}
}
for(const [source,isGuest,purple] of [[owner,false,'#1B142D'],[guest,true,'#130D21']]){
 const paint=actualPaint(source,isGuest,purple),old=actualPaint(undo(source),isGuest,purple)
 for(const theme of [{mode:'fluctuating',hue:null},{mode:'sun',hue:null},{mode:'custom',hue:217}]){
  const on=paint(true,theme);assert.deepEqual(on,old(true,theme));assert.equal(on.meta,'#000000')
  const off=paint(false,theme);assert.deepEqual(off,{attrs:['data-hb-sun-purple'],props:[],meta:purple})
  assert.deepEqual(paint(true,theme),on);assert.deepEqual(paint(false,theme),off)
 }
}
console.log('PASS exact historical and restored owner/guest Sun assets, fixed approved no-Sun colors, inherited Sun-on palette and reversible toggles')
