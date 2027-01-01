// Apply the shared UI to a private snapshot of the installed app, never to a checkout.
import {spawnSync} from 'node:child_process'
import {resolve,join,relative,dirname,sep} from 'node:path'
import {readFileSync,writeFileSync,mkdirSync,cpSync,existsSync,readdirSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {integrateContinuity} from './continuity.mjs'
import {sharedCameraFollowup,ownerContinuityFollowup,nativePlaybackFollowup} from './continuity-followup.mjs'
import {presentationFollowup} from './presentation-followup.mjs'
import {cameraGestureFollowup} from './camera-gesture-followup.mjs'
import {harnessLightFollowup} from './harness-light-followup.mjs'
const root=fileURLToPath(new URL('../',import.meta.url))
const tool=file=>join(root,'tools',file)
const read=p=>readFileSync(p,'utf8')
const [original,output,next]=process.argv.slice(2)
const base=resolve(original),stage=resolve(output)
if(!next||!/^\d{4}\.\d\d\.\d\d\.\d+$/.test(next))throw Error('Supply a version to the static release tool')
if(existsSync(stage)||stage.startsWith(root)||stage.startsWith(base+sep))throw Error('Use a fresh private release directory')
function run(script,...args){
 const res=spawnSync(process.execPath,[script,...args],{encoding:'utf8',windowsHide:true})
 if(res.status!==0)throw Error(res.stderr.slice(0,800))
 return JSON.parse(res.stdout)
}
const installer=join(root,'modules/desktop/messages/static-release.mjs')
const before=run(installer,'check',base)
if(Number(next.split('.').at(-1))<=Number(before.worker))throw Error('Advance the installed cache generation')
const site=join(stage,'site')
mkdirSync(stage,{recursive:false})
cpSync(base,site,{recursive:true})
const sensorMode=process.argv.includes('--sensor-only')
const followupMode=process.argv.includes('--continuity-followup')
const presentationMode=process.argv.includes('--presentation-followup')
const gestureMode=process.argv.includes('--gesture-followup')
const harnessMode=process.argv.includes('--harness-followup')
if((followupMode||presentationMode||gestureMode||harnessMode)&&(sensorMode||process.argv.includes('--include-sensor')))throw Error('Separate sensor update from camera continuity')
const brand=sensorMode||followupMode||presentationMode||gestureMode||harnessMode?[]:run(tool('installed-ui.mjs'),site,'--deployed-site')
function edit(name,modify){
 const path=join(site,name),source=read(path)
 const after=modify(source)
 if(after===source)throw Error('Expected client integration point changed in '+name)
 writeFileSync(path,after)
}
function one(source,from,to){
 if(source.split(from).length!==2)throw Error('Review current integration point '+from.slice(0,42))
 return source.replace(from,()=>to)
}
if(sensorMode||process.argv.includes('--include-sensor')){
 // A sensor-only release starts from the currently deployed client receipt.
 // Use the original updater and stamper. Do not start or stop an input here.
 const index=JSON.parse(read(join(root,'modules/browser.json')))
 const folder='public/housebot/sensor/'
 const files=['sensors.mjs','sensor-browser-livekit-producer.candidate.mjs']
 const worker=read(join(site,folder,'worker.js'))
 const current=worker.match(/const VERSION='(\d+)'/)?.[1]
 if(!current)throw Error('Read the existing sensor cache version first')
 const version=String(Number(current)+1)
 for(const file of files){
   const src=index[folder+file]
   if(!src||src.bindings?.length)throw Error('Expected mapped portable sensor source')
   const input=read(join(root,src.file))
   writeFileSync(join(site,folder+file),input)
   brand.push(folder+file)
 }
 for(const name of ['index.html','app.mjs','worker.js']){
   const file=folder+name
   edit(file,s=>s.replaceAll('sensors.mjs?v='+current,'sensors.mjs?v='+version)
     .replaceAll('app.mjs?v='+current,'app.mjs?v='+version)
     .replace("release:'"+current+"'","release:'"+version+"'")
     .replace("VERSION='"+current+"'","VERSION='"+version+"'")
     .replace("housebot-portable-sensor-v"+current+"'","housebot-portable-sensor-v"+version+"'"))
   brand.push(file)
 }
 const nextWorker=read(join(site,folder+'worker.js'))
 if(!nextWorker.includes("VERSION='"+version+"'")||!nextWorker.includes('sensors.mjs?v='+version)||
    !nextWorker.includes('app.mjs?v='+version)||!nextWorker.includes('housebot-portable-sensor-v'+version))throw Error('Inconsistent sensor release')
 console.log('Sensor cache transition',current,version)
}
if(harnessMode){
 if(before.marker!=='2027.01.01.251')throw Error('Verify preceding gesture release')
 edit('shell.html',harnessLightFollowup)
 edit('public/housebot-brand.css',x=>x+'\n'+read(join(root,'packages/ui/harness-light.css')))
 edit('public/app.webmanifest',x=>{const m=JSON.parse(x);if(m.theme_color!=='#130D21'||m.background_color!=='#130D21')throw Error('Review actual Harness manifest palette');m.theme_color=m.background_color='#f3f4f6';return JSON.stringify(m,null,2)+'\n'})
 brand.push('shell.html','public/housebot-brand.css','public/app.webmanifest')
}else if(gestureMode){
 if(before.marker!=='2027.01.01.250')throw Error('Verify preceding presentation release')
 edit('public/housebot/shared-room-camera.mjs',x=>cameraGestureFollowup(x,before.marker,next))
 edit('public/housebot/shared-room-camera.css',x=>x+read(join(root,'packages/ui/camera-gesture.css')))
 edit('public/housebot/app.mjs',x=>x.replaceAll('v='+before.marker,'v='+next))
 edit('public/housebot/index.html',x=>one(x,'app.mjs?v='+before.marker,'app.mjs?v='+next))
 brand.push('public/housebot/shared-room-camera.mjs','public/housebot/shared-room-camera.css','public/housebot/app.mjs','public/housebot/index.html')
}else if(presentationMode){
 if(before.marker!=='2027.01.01.249')throw Error('Verify preceding presentation release')
 edit('public/housebot/guest-owner-settings.mjs',x=>presentationFollowup(x,'settings',before.marker,next))
 edit('public/housebot/shared-room-camera.mjs',x=>presentationFollowup(x,'shared',before.marker,next))
 edit('public/housebot/shared-room-camera.css',x=>x+'\n'+read(join(root,'packages/ui/camera-presentation.css')))
 edit('public/housebot-brand.css',x=>presentationFollowup(x,'brand',before.marker,next))
 edit('public/housebot/app.mjs',x=>x.replaceAll('v='+before.marker,'v='+next).replace("from './guest-owner-settings.mjs'","from './guest-owner-settings.mjs?v="+next+"'"))
 edit('public/housebot/index.html',x=>one(x,'app.mjs?v='+before.marker,'app.mjs?v='+next))
 brand.push('public/housebot/guest-owner-settings.mjs','public/housebot/shared-room-camera.mjs','public/housebot/shared-room-camera.css','public/housebot-brand.css','public/housebot/app.mjs','public/housebot/index.html')
}else if(followupMode){
 if(before.marker!=='2027.01.01.248')throw Error('Verify exact preceding continuity release')
 edit('public/housebot/shared-room-camera.mjs',x=>sharedCameraFollowup(x,before.marker,next))
 edit('public/housebot/shared-room-camera.css',x=>x+'\n'+read(join(root,'packages/ui/continuity-followup.css')))
 edit('public/housebot/app.mjs',x=>ownerContinuityFollowup(x,before.marker,next))
 edit('public/housebot/index.html',x=>one(x,'app.mjs?v='+before.marker,'app.mjs?v='+next))
 const nativeInput=process.argv[process.argv.indexOf('--native-preimage')+1]
 if(!process.argv.includes('--native-preimage')||!nativeInput)throw Error('Exact served native helper preimage required')
 const nativePrior=read(nativeInput)
 if(createHash('sha256').update(nativePrior).digest('hex')!=='14cb23c8dadf989a43ccbfacc5ae6c13b3f2fda313f8ed82db91548110c8b957')throw Error('Native helper preimage changed')
 const nativeAsset='public/housebot/native-camera-playback-'+next.split('.').at(-1)+'.mjs'
 if(existsSync(join(base,nativeAsset)))throw Error('Versioned native asset must be new')
 writeFileSync(join(site,nativeAsset),nativePlaybackFollowup(nativePrior),{flag:'wx'})
 brand.push('public/housebot/shared-room-camera.mjs','public/housebot/shared-room-camera.css','public/housebot/app.mjs','public/housebot/index.html',nativeAsset)
}else if(!sensorMode){
const uiFile=name=>read(join(root,'packages/ui',name))
const shared='public/housebot-layout.mjs'
writeFileSync(join(site,shared),uiFile('navigation.mjs')+'\n'+uiFile('composition.mjs'))
brand.push(shared)
const moduleUrl='/housebot-layout.mjs?v='+next
// Preserve all existing transitions, including the existing sheets and score motion.
for(const name of ['public/finish.css','public/readings.css']){
 edit(name,source=>{
  const parts=source.split(/@media\(prefers-reduced-motion:(no-preference|reduce)\)\s*\{/)
  let css=parts[0]
  for(let n=1;n<parts.length;n+=2){
   const segment=parts[n+1];let depth=1,i=0
   while(i<segment.length&&depth){if(segment[i]==='{')depth++;else if(segment[i]==='}')depth--;i++}
   if(depth)throw Error('Review motion rules in '+name)
   css+=(parts[n]==='no-preference'?segment.slice(0,i-1):'')+segment.slice(i)
  }
  return css
 })
 brand.push(name)
}
edit('public/app.mjs',s=>{
 s=one(s,"const color=recorder.open?'#000000':normalTheme","const color=normalTheme")
 s=one(s,"from './agents.mjs?v=2026.12.26.231'","from './agents.mjs?v="+next+"'")
 s=one(s,"from './board.mjs?v=2026.12.26.220'","from './board.mjs?v="+next+"'")
 s=s.replace("system:'turtle-hares'","system:'housebot harness'").replace('Allow notifications for turtle-hares','Allow notifications for housebot harness')
 s=one(s,"rosterChanged:()=>{paintRoute();","rosterChanged:()=>{queueMicrotask(()=>updateRoster(agents.members()));paintRoute();")
 s=one(s,'function installWorkspaceTabs(){' ,'function installWorkspaceTabs(){\n composeWorkspace(document)')
 s=one(s,"page.style.setProperty('--page-bottom',Math.round(foot.top)+'px')",
   "page.style.setProperty('--page-top',Math.round(bounds.top)+'px');page.style.setProperty('--page-bottom',Math.round(foot.top)+'px')")
 const i=s.indexOf(' function choose(id){',s.indexOf('function installWorkspaceTabs(){'))
 const j=s.indexOf(' for(const [id,sheet] of Object.entries(roots))',i)
 if(i<0||j<=i)throw Error('Review current workspace tab dispatch')
 // The existing conversation implementation keeps message anchors across history paging.
 s=s.slice(0,i)+` const workspaceTabs=retainedTabs({current:()=>current,enter:id=>visit(id),refresh:id=>visit(id,true),
    scroll:id=>scroller(id),home:(id,node)=>id==='all'?Math.max(0,node.scrollHeight-node.clientHeight):0})
 function choose(id){return workspaceTabs.tap(id)}
`+s.slice(j)
 return "import {retainedTabs,composeWorkspace,updateRoster} from '"+moduleUrl+"';\n"+s
})
edit('public/agents.mjs',s=>{
 s=one(s,"button.dataset.agentKey=row.key","button.dataset.agentKey=row.key;button.dataset.condition=row.disabled||row.offline?'offline':row.busy?'working':'idle'")
 s=one(s,"const frame=el('span','agentArt')","const frame=el('span','agentArt');frame.dataset.initial=row.name?.trim().slice(0,1).toUpperCase()||''")
 return s
})
brand.push('public/agents.mjs')
edit('public/board.mjs',s=>{
 s=one(s,"const owner=o=>names.get(o)||o||'Unassigned'","const owner=o=>names.get(o)||assignedName(o)")
 s=one(s,"if(c.linked)by.append(el('span','workLive'", "if(c.linked&&c.owner)by.querySelector('.claimName').dataset.hbOwner=c.owner; if(c.linked)by.append(el('span','workLive'")
 s=one(s,"info.append(el('span','cardContext',parent?.title||plan?.title||'No plan'))","if(parent?.title||plan?.title)info.append(el('span','cardContext',parent?.title||plan?.title))")
 s=one(s,"info.append(priorityIndicator(c.priority))","if(cleanPriority(c.priority)!==50)info.append(priorityIndicator(c.priority))")
 s=one(s,"$('workState').textContent=value","$('workState').textContent=/^Synced /.test(value)?'':value")
 const source=s.indexOf(" $('cardsTab').onclick=")
 const end=s.indexOf("\n",s.indexOf(" $('tablesTab').onclick=",source))
 if(source<0||end<source)throw Error('Review workspace mode actions')
 const modeSwitch=` const modeKey=()=>page==='libraryTasks'?'cards':page
 const modeMemory=new Map()
 const workspaceModes=retainedTabs({
  current:modeKey,
  scroll:()=>page==='cards'||page==='libraryTasks'?($('lane-'+lane)||content):content,
  refresh:()=>sync(),
  enter:which=>{
    if(!canOpen())return
    const old=modeKey()
    if(old)modeMemory.set(old,{query:$('workFind').value,scope:$('taskScope').value,chosen,lane,activeTable})
    const saved=modeMemory.get(which)
    if(page==='libraryTasks'&&which!=='cards')chosen=''
    if(saved){chosen=saved.chosen;lane=saved.lane}
    if(which==='tables'&&saved?.activeTable)showTable(saved.activeTable)
    else open(which)
    if(saved&&!isTablePage()){
     $('workFind').value=saved.query;$('taskScope').value=saved.scope;render()
    }
  }
 })
 for(const id of ['cards','plans','table','tables'])$(id+'Tab').onclick=()=>workspaceModes.tap(id)
`
 s=s.slice(0,source)+modeSwitch+s.slice(end)
 return "import {retainedTabs,assignedName} from '"+moduleUrl+"';\n"+s
})
brand.push('public/board.mjs')
edit('shell.html',s=>one(s,'<button id="linkDevice">','<a class="hb-pair" href="/housebot/?pair-device=1"><svg aria-hidden="true"><use href="/icons.svg#qr-code"/></svg>Pair device</a><button id="linkDevice">'))
edit('public/housebot/index.html',s=>one(s,'./app.mjs?v=2026.12.30.owner3','./app.mjs?v='+next)
 .replace('</svg>History</button>','</svg>Calls</button>')
 .replace('<link rel="stylesheet" href="./archive-view.css">','')
 .replace('Pair Housebot','Pair housebot').replaceAll('Install Housebot','Install housebot').replace('aria-label="Housebot"','aria-label="housebot"'))
edit('public/housebot/calls-view.mjs',s=>{
 const start=s.indexOf(' function render(){list.replaceChildren();')
 const end=s.indexOf(' async function refresh(',start)
 if(start<0||end<start||!s.includes('intercom.owner.calls.audio'))throw Error('Check the existing call playback contract')
 const component=read(join(root,'packages/ui/call-row.mjs'))
 s=s.slice(0,start)+` function render(){
  list.replaceChildren(...rows.map(row=>callRow(row,duration,open)))
  status.textContent=rows.length?'':'No calls yet.'
 }
`+s.slice(end)
 return component+'\n'+s.replace('show(){visible=true;void refresh();','show(){visible=true;').replace("title.textContent=r.caller||'Guest'","title.textContent=callerLabel(r)").replace("meta.textContent=date(r.connected)","meta.textContent=callDate(r.connected)")
})
edit('public/housebot/app.mjs',s=>{
 s=one(s,"'Updated '+new Date().toLocaleTimeString()","''")

 // Retain the stored pane and routing key. Only the existing call-history view mounts.
 s=one(s,"import {mountHistory} from './history-view.mjs';","import {mountCalls} from './calls-view.mjs?v="+next+"';")
 s=one(s,'const h=mountHistory(root,{request,newClient})','const h=mountCalls(root,{request,newClient})')
 s=one(s,"history:['History']","history:['Calls']")
 s=one(s,"notice(selected,['room','cameras'].includes(selected)?'':'');","notice(selected,'');")
 s=one(s,'for(const b of document.querySelectorAll(\'[data-view]\'))b.onclick=()=>select(b.dataset.view)',
 `const liveStage=group($('content'),'section','hb-live-stage');liveStage.hidden=true
 const productTabs=retainedTabs({
  current:()=>presented,
  scroll:id=>id==='cameras'?(sharedOwnerView?.host.shadowRoot?.querySelector('.camera-grid')||page):page,
  enter:id=>select(id),
  refresh:id=>{
    if(id==='room'||id==='cameras'){sharedOwnerLastInventory=0;return refreshRoom()}
    const pane=panes.get(id)
    if(id==='history'&&pane.media[0]?.refresh)return pane.media[0].refresh()
    return load(id,true)
  }
 })
 bindTabs($('shell'),productTabs)`)
 s=one(s,'const root=panes.get(selected).root;if(sharedOwnerView.host.parentNode!==root)','const root=liveStage;if(sharedOwnerView.host.parentNode!==root)')
 s=one(s,"view=presented=viewName;const current=", "view=presented=viewName;liveStage.hidden=!['room','cameras'].includes(view);const current=")
 s=one(s,"if(view!==selected)return;page.scrollTop=current.scroll;if(['room','cameras'].includes(selected))void sharedOwner(selected)","if(view!==selected)return;page.scrollTop=current.scroll")
 s=one(s,"sharedOwnerView?.close();sharedOwnerView=null;", "sharedOwnerView?.host.remove();sharedOwnerView?.close();sharedOwnerView=null;")
 s=one(s,'mediaViews.push(audio,guests);','arrangePreferences(root);mediaViews.push(audio,guests);')
 s="import {retainedTabs,bindTabs,arrangePreferences,group} from '"+moduleUrl+"';\n"+s
 const at=s.indexOf("const tools=node('section',null,'owner-settings-tools');")
 const end=s.indexOf('const guestClient=newClient()',at)
 if(at<0||end<at||!s.slice(at,end).includes("Camera sync"))throw Error('Review current owner settings')
 s=s.slice(0,at)+s.slice(end)
 s=one(s,'root.append(tools);','')
 s=one(s,'deviceSection.append(pair);root.prepend(deviceSection);',`const ipad=node('button','iPad mode','settings-row')
 ipad.type='button';ipad.onclick=()=>select('ipad')
 const actions=node('div',null,'device-actions')
 actions.append(pair,ipad)
 deviceSection.append(actions);root.prepend(deviceSection);`)
 s=one(s,"$('openCameraSync').hidden=true;$('roomCaptureLaunch').hidden=view!=='room';",
    "$('openCameraSync').hidden=view!=='cameras';$('roomCaptureLaunch').hidden=view!=='room';")
 s=one(s," let captureButton=$('roomCaptureLaunch')",
    " const syncAction=$('openCameraSync');syncAction.setAttribute('aria-label','Camera sync');syncAction.textContent='Sync';$('state').before(syncAction);\n let captureButton=$('roomCaptureLaunch')")
 s=one(s,"entry.style.cssText='border-top:1px solid #323232;padding:0 2px 3px'","entry.className='device-entry'")
 s=one(s,"heading.style.cssText='padding:12px 0;cursor:pointer;overflow-wrap:anywhere;font-size:14px'","heading.className='device-summary'")
 s=s.replace("offline?'Housebot offline':'Pair Housebot'","offline?'housebot offline':'Pair housebot'")
 s=one(s,'approvals.fromLink()',`approvals.fromLink()
 if(new URL(location.href).searchParams.get('pair-device')==='1'){
  history.replaceState(null,'',location.pathname)
  void approvals.scan()
 }`)
 return one(s,"node('button','Pair sensor','settings-row')","node('button','Pair device','settings-row')")
  .replace("node('button','Room capture')","node('button','Scan room')")
  .replace("from './shared-room-camera.mjs'","from './shared-room-camera.mjs?v="+next+"'")
})
edit('public/housebot/shared-room-camera.css',s=>[s,uiFile('room-installed.css'),uiFile('station-layout.css'),uiFile('scene.css'),uiFile('media-composition.css')].join('\n'))
edit('public/housebot/shared-room-camera.mjs',s=>{
 s=one(s,"x:v.x+7,y:v.y-7","x:Math.min(w-5,Math.max(5,v.x+(v.x+displayName.length*6.6+10>w?-7:7))),y:Math.max(14,Math.min(h-6,v.y-7)),'text-anchor':v.x+displayName.length*6.6+10>w?'end':'start'")
 s=one(s,'function mountRoom(cap,section){',`function mountRoom(cap,section){
 let manipulated=false
 const rememberGesture=e=>{if(e.isTrusted)manipulated=true}
 section.addEventListener('pointerdown',rememberGesture,{passive:true})
 section.addEventListener('wheel',rememberGesture,{passive:true})
 `)
 s=one(s,"roomViewer=v;if(hadPreview||rememberRoomView)","roomViewer=v;if(!manipulated&&!rememberRoomView&&Math.abs(v.viewState().zoomFactor-1)<.001)v.zoom(Math.max(1.17,Math.min(1.45,box.clientHeight/box.clientWidth*1.22)));if(hadPreview||rememberRoomView)")
 s=one(s," function setView(view){paused=false;",""+` const wide=matchMedia('(min-width:800px) and (min-height:480px)')
 let displayed=''
 function arrangeCameras(){
   if(closed||!panels.room)return
   const onCamera=displayed==='cameras'
   const count=tiles.filter(t=>!t.button.hidden).length
   const atlas=onCamera&&wide.matches&&count===3&&panels.cameras?.querySelector('.camera-play-overlay')?.hidden
   const change=layout.classList.contains('camera-atlas')!==!!atlas
   layout.dataset.feeds=String(count)
   layout.classList.toggle('camera-atlas',!!atlas)
   panels.room.hidden=displayed!=='room'&&!atlas
   if(change&&atlas)requestAnimationFrame(()=>{roomViewer?.requestRender();void refreshProjection()})
 }
 wide.addEventListener('change',arrangeCameras)
 function setView(view){displayed=view;paused=false;`)
 s=one(s,"layout.classList.toggle('camera-only',view==='cameras');","layout.classList.toggle('camera-only',view==='cameras');arrangeCameras();")
 s=one(s,"debugView?.resume();detailSizer?.update();","arrangeCameras();debugView?.resume();detailSizer?.update();")
 s=one(s,"closed=true;debugView?.close();","closed=true;wide.removeEventListener('change',arrangeCameras);debugView?.close();")
 s=one(s,'shadow.prepend(layout);' ,'mediaDeck(layout,panels.room,panels.cameras);shadow.prepend(layout);')
 s="import {mediaDeck} from '"+moduleUrl+"';\n"+s
 // The resident debug feed has no place among live camera cards. The owner API remains available.
 s=one(s,"debugWanted=view==='cameras'","debugWanted=false")
 s=one(s,'debugView=makeDebug();if(debugView)strip.append(debugView.card);','')
 s=one(s,'t.state.textContent=status;t.state.title=text;',`t.button.dataset.state=playing?'live':status==='Unavailable'?'offline':'pending';t.state.textContent=status;t.state.title=status;`)
 s=one(s,'t.state.textContent=text;t.state.title=text;',`t.button.dataset.state=good?'live':text==='Unavailable'?'offline':'pending';t.state.textContent=good?'Live':text==='Unavailable'?'Unavailable':'Connecting';t.state.title=t.state.textContent;`)
 // Use the same roles as the home app. Natural splat colors and camera frames are unchanged.
 return s.split('\n').map(line=>{
  if(line.includes("style.href='/housebot/shared-room-camera.css'"))line=line.replace("style.href='/housebot/shared-room-camera.css'","style.href='/housebot/shared-room-camera.css?v="+next+"'")
  if(line.includes('data-room-edge'))line=line.replaceAll('#67a5ff','var(--geometry)')
  if(line.includes('function paintOverlay'))line=line.replaceAll('#67a5ff','var(--camera-base)').replaceAll('#c9ddff','var(--text)')
  return line.replaceAll('#ff5cc8','var(--camera)')
 }).join('\n')
})
integrateContinuity({edit,uiFile,next,brand})
} // Existing home and harness templates
const after=run(installer,'stamp',site,next)
const digest=p=>createHash('sha256').update(readFileSync(p)).digest('hex')
const changed=[]
function walk(folder){
 for(const f of readdirSync(folder,{withFileTypes:true})){
  const actual=join(folder,f.name)
  if(f.isDirectory()){walk(actual);continue}
  if(!f.isFile())throw Error('Unexpected overlay asset')
  const key=relative(site,actual).split(sep).join('/')
  const prior=join(base,key)
  if(!existsSync(prior)||digest(prior)!==digest(actual)){
   if(!brand.includes(key)&&!['shell.html','public/app.mjs','public/worker.js','public/release.json','public/housebot/app.mjs',
    'public/housebot/shared-room-camera.mjs','public/housebot/shared-room-camera.css','public/housebot/calls-view.mjs'].includes(key))throw Error('Unplanned change '+key)
   changed.push(key)
  }
 }
}
walk(site)
for(const key of changed.filter(x=>/\.m?js$/.test(x))){
 const checked=spawnSync(process.execPath,['--check',join(site,key)],{encoding:'utf8',windowsHide:true})
 if(checked.status!==0)throw Error('Syntax check failed '+key+' '+checked.stderr.slice(0,280))
}
writeFileSync(join(stage,'updates.json'),JSON.stringify(changed,null,2))
console.log(JSON.stringify({from:before.marker,to:after.marker,changed:changed.length}))
