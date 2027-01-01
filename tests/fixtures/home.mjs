import {mkdtemp,readFile,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {execFileSync} from 'node:child_process'
import {identity, random} from '../../packages/wire/identity.mjs'
import {createPairAuthority} from '../../services/enrollment/housebot-pairing.mjs'
import {deviceSession} from '../../services/enrollment/session.mjs'
import {prepareDisplay} from '../../packages/enrollment/display.mjs'
import {python} from '../../tools/runtime.mjs'

export const microphone = {name:'Desk microphone',location:'Studio',scope:'housebot-sensor',
  caps:[{kind:'microphone',key:'microphone-main',sampleRate:48000,channels:1}]}
export const host = {name:'Studio computer',location:'Studio',scope:'housebot-harness-host'}
export const camera = {name:'Wide camera',location:'Workshop',scope:'housebot-sensor',
  caps:[{kind:'camera',key:'camera-main',width:1280,height:720}]}

export async function fixture(origin='https://home.invalid',harness=true) {
  const folder=await mkdtemp(join(tmpdir(),'housebot-'))
  const file=join(folder,'grants.json'), desk=await identity(), board=harness?await (await import('./board.mjs')).boardFixture():null
  const credentials=new Map(), legacy=new Map()
  let owner='sample-home', clock=0, authority, open=true
  const reload=()=>authority=createPairAuthority({file,origin,owner:()=>owner,now:()=>Date.now()+clock,
    extensions:harness?{[host.scope]:'Harness host'}:{},legacyProfile:id=>legacy.get(id)})
  reload()
  // Bootstrap a generated owner through the existing Station path. Only test identities.
  const invitation=await authority.issue('create',random(24))
  const handset=await identity()
  const app=await authority.admit({type:'pair',pk:handset.pk,grant:new URL(invitation.url).hash.slice(6)},desk.pk)
  const appRecord={...app,privateKey:handset.privateKey}
  const ownerSession=async(kind)=>{
    // Trusted publisher contexts for the two existing owner paths.
    const session=kind==='housebot'?await deviceSession(authority,desk,appRecord):null
    const current=owner, ctx={viewerId:session?.viewerId,active:()=>open&&owner===current}
    return (op,input)=>authority.provide(op,input,ctx)
  }
  async function setup(d,record) {
    const {scope,viewerId,deliver}=await deviceSession(authority,desk,record)
    const current=owner,active=()=>open&&owner===current
    if(scope!==d.scope)throw Error('Unexpected scope')
    const data={name:d.name,location:d.location}
    if(scope===host.scope) {
      const invite=await board.invite(d.name)
      const {code}=await deliver({code:invite.code})
      const linked=await board.claim(code)
      if(linked.id!==invite.id||linked.label!==d.name)throw Error('Wrong board link')
      data.capabilities=[{kind:'board'}]
      data.linkedId=linked.id
    } else if(scope===microphone.scope) {
      const path=fileURLToPath(new URL('register.py',import.meta.url))
      const receipt=JSON.parse(execFileSync(python,['-B',path],{
        input:JSON.stringify({viewerId,caps:d.caps}),encoding:'utf8',windowsHide:true}))
      if(receipt.status!=='registered-no-media')throw Error('Missing sensor receipt')
      data.capabilities=receipt.sources
    } else throw Error('Unsupported fixture')
    return authority.complete(viewerId,scope,data,active)
  }
  async function display(d, time=Date.now()+clock) {
    const screen=await prepareDisplay(origin,d.scope,time)
    let stopped=false, final=false, last, step, captured
    const remember=record=>{captured=record;credentials.set(record.viewerId,record)}
    const start=()=>screen.connect(payload=>{
      last=payload
      return authority.admit(payload,desk.pk)
    },remember,async record=>{final=true;return setup(d,record)})
    async function listen(){
      while(!stopped&&open&&Date.now()+clock<screen.expiresAt) {
        const result=await start()
        if(result||final||stopped||!open)return result
        await new Promise(resolve=>setTimeout(resolve,150))
      }
      return null
    }
    step=listen()
    return {url:screen.url,expiresAt:screen.expiresAt,done:step,
      reconnect:()=>deviceSession(authority,desk,captured),
      repeat:()=>authority.admit(last,desk.pk), stop:()=>{stopped=true}}
  }
  return {ownerSession,display,origin,board,reload,credentials,legacy,
    authority:()=>authority,desk,read:async()=>JSON.parse(await readFile(file,'utf8')),
    tick:ms=>clock+=ms,home:value=>owner=value,
    async close(){open=false;board?.close();await rm(folder,{recursive:true,force:true})}}
}
