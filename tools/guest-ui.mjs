// Build the separately served guest client against the installed guest source.
// Grant, signature, visit dates, media-policy and call controls stay upstream.
import {readFileSync,writeFileSync,mkdirSync,existsSync} from 'node:fs'
import {join,resolve,dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {mark} from '../packages/ui/brand.mjs'
import {nativePlaybackFollowup} from './continuity-followup.mjs'
const root=fileURLToPath(new URL('../',import.meta.url)),portable=process.argv[2]==='--portable';
const [from,to,version]=portable?[join(root,'modules/guest/owner-release/server/public/housebot/guest'),process.argv[3],process.argv[4]]:process.argv.slice(2)
if(!from||!to||!/^20\d\d\.\d\d\.\d\d\.\d+$/.test(version)||existsSync(to))throw Error('Use --portable <fresh-public-directory> <version>, or supply prior guest assets, a fresh output directory and hub version')
const src=file=>readFileSync(join(from,file),'utf8')
const ui=name=>readFileSync(new URL('../packages/ui/'+name,import.meta.url),'utf8')
const hash=s=>createHash('sha256').update(s).digest('hex')
const replace=(s,a,b)=>{
 if(s.split(a).length!==2)throw Error('Review the guest integration point '+a.slice(0,45))
 return s.replace(a,()=>b)
}
const workspace=ui('theme.css').match(/--workspace:([^;]+)/)[1]
const previous=Object.fromEntries(['index.html','guest.css','guest.mjs'].map(file=>[file,src(file)]))
// Fresh installations use the checked-in, independently reviewed signed guest
// client, not a private previous deployment. Existing-home overlays below retain
// their exact prior-version checks and are not part of this build.
if(portable){
 let html=previous['index.html'];html=replace(html,'<html lang="en">','<html lang="en" class="hb-visit">');html=replace(html,'name="theme-color" content="#000"','name="theme-color" content="'+workspace+'"');html=replace(html,'<body><header><div class="brand"><strong>Housebot</strong><span>Guest</span></div>','<body><header class="housebot-header"><div class="brand">'+mark()+'<span>housebot guest</span></div>');html=replace(html,'<title>Housebot Guest</title>','<title>housebot guest</title>');html=html.replace(/guest\.css\?v=[^"']+/, 'guest.css?v='+version).replace(/guest\.mjs\?v=[^"']+/, 'guest.mjs?v='+version);
 const guestCSS=previous['guest.css']+'\n'+ui('theme.css')+'\n'+ui('visit.css');
 const files=new Map([['housebot/guest/index.html',Buffer.from(html)],['housebot/guest/guest.css',Buffer.from(guestCSS)],['housebot/guest/guest.mjs',readFileSync(join(from,'guest.mjs'))],['housebot/guest/guest-media.mjs',readFileSync(join(from,'guest-media.mjs'))],['housebot/guest/orbit-controls-r180.mjs',readFileSync(join(from,'orbit-controls-r180.mjs'))],['icons.svg',readFileSync(join(root,'modules/client-harness/icons.svg'))],['noto-sans-mono.ttf',readFileSync(join(root,'packages/ui/fonts/noto-sans-mono.ttf'))],['housebot/room-viewer.mjs',readFileSync(join(root,'modules/client-browser/public/housebot/room-viewer.mjs'))]]);
 for(const name of ['three.module.min.js','three.core.min.js','spark.module.min.js','Pass.js'])files.set('housebot/vendor/'+name,readFileSync(join(root,'modules/client-home/vendor',name)));
 mkdirSync(resolve(to));const receipts=[];for(const [name,bytes] of files){const file=join(to,name);mkdirSync(dirname(file),{recursive:true});writeFileSync(file,bytes,{flag:'wx'});receipts.push({path:name,sha256:hash(bytes),bytes:bytes.length})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({kind:'portable-guest-public-source',version,protocol:'existing-signed-guest-read',receipts},null,2),{flag:'wx'});console.log('Portable guest built from public source:',receipts.length,'assets');process.exit(0)
}

if(process.argv.includes('--gesture-followup')){
 const prior='2027.01.01.250',expected={"index.html": "50eb606fc218c0fae18e9b3dcd29ee98cf2256f0d8d6ccf5b5f6406668a1cb5e", "guest.css": "3a92294c47381c8b87f62deb6ffee5f757e66fccced6cacb2c8253052ecb173f", "guest.mjs": "7a69e75f93a67ade833efd4a480d823804f6be139ef9cb77c7a67193c6d05724"};
 for(const [name,digest] of Object.entries(expected))if(hash(previous[name])!==digest)throw Error('Review actual previous guest '+name)
 const files={'index.html':previous['index.html'].replaceAll('v='+prior,'v='+version),'guest.mjs':previous['guest.mjs'].replaceAll('v='+prior,'v='+version),'guest.css':previous['guest.css']};mkdirSync(resolve(to));const receipts=[];for(const [path,value] of Object.entries(files)){writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(previous[path]),after:hash(value)})}writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest gesture version follow-up',receipts.map(x=>x.path).join(', '));process.exit(0)
}
if(process.argv.includes('--presentation-followup')){
 const prior='2027.01.01.249',expected={'index.html':'79f26dfa6492ea8f31ede8f39b412e3284b8ad98d4c320722868a358d06b9f97','guest.css':'3a92294c47381c8b87f62deb6ffee5f757e66fccced6cacb2c8253052ecb173f','guest.mjs':'9254cd9f264fc97baad6958125557876924146025e9e928ca12af8ef2e2a6a92'};
 for(const [name,digest] of Object.entries(expected))if(hash(previous[name])!==digest)throw Error('Review actual previous guest '+name)
 const files={'index.html':previous['index.html'].replaceAll('v='+prior,'v='+version),'guest.mjs':previous['guest.mjs'].replaceAll('v='+prior,'v='+version),'guest.css':previous['guest.css']};mkdirSync(resolve(to));const receipts=[];for(const [path,value] of Object.entries(files)){writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(previous[path]),after:hash(value)})}writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest presentation version follow-up',receipts.map(x=>x.path).join(', '));process.exit(0)
}
if(process.argv.includes('--continuity-followup')){
 const prior='2027.01.01.248';
 const expected={'index.html':'c58dba827ddc5cbaedadbc633a263b1c3ebda8d7f3bb4805e36a062ad8c569de','guest.css':'3a92294c47381c8b87f62deb6ffee5f757e66fccced6cacb2c8253052ecb173f','guest.mjs':'9e4ee3295518a7e1f2709c205f0b2b4816824851963979967c479ba1399ff0e5'}
 for(const [name,digest] of Object.entries(expected))if(hash(previous[name])!==digest)throw Error('Review exact deployed guest input '+name)
 const files={'index.html':replace(previous['index.html'],'<span>housebot</span></div><span class="visit-label">guest</span>','<span>housebot guest</span></div>').replaceAll('v='+prior,'v='+version),'guest.mjs':previous['guest.mjs'].replaceAll('v='+prior,'v='+version),'guest.css':previous['guest.css']}
 mkdirSync(resolve(to))
 const receipts=[];for(const [path,value] of Object.entries(files)){writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(previous[path]),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest continuity follow-up',receipts.map(r=>r.path).join(', '));process.exit(0)
}
let html=previous['index.html'],js=previous['guest.mjs']
html=replace(html,'name="theme-color" content="#000"','name="theme-color" content="'+workspace+'"')
html=replace(html,'<body><header><div class="brand"><strong>housebot</strong><span>guest</span></div>',
 '<body><header class="housebot-header"><div class="brand">'+mark()+'<span>housebot</span></div><span class="visit-label">guest</span>')
html=replace(html,'<html lang="en">','<html lang="en" class="hb-visit">')
html=replace(html,'<link rel="stylesheet" href="./guest.css?v=guest-call-modal1">','<link rel="stylesheet" href="/housebot-brand.css?v='+version+'"><link rel="stylesheet" href="./guest.css?v='+version+'">')
html=replace(html,'./guest.mjs?v=guest-roomstatus1','./guest.mjs?v='+version)
js=replace(js,'shared-room-camera.mjs?v=guest-roomstatus1','shared-room-camera.mjs?v='+version)
js="import {retainedTabs} from '/housebot-layout.mjs?v="+version+"';\n"+js
js=replace(js,"function tab(name,ic,id){const b=button('',()=>switchView(id));",`
const visitTabs=retainedTabs({
 current:()=>view,enter:switchView,
 scroll:id=>id==='cameras'?roomView?.host.shadowRoot?.querySelector('.camera-grid'):id==='access'?panels.access:id==='guests'?guestMeetingRoot:null,
 refresh:async id=>{
  if(id==='room'||id==='cameras')roomView?.tick()
  if(grant?.state==='accepted'&&!cachedVisit)await checkVisit()
 }
})
function tab(name,ic,id){const b=button('',()=>visitTabs.tap(id));`)
js=replace(js,'view=next;app.hidden=',"view=next;document.body.dataset.visitView=next;app.hidden=")
js=replace(js,"app.className='';panels={}","app.className='';delete document.body.dataset.visitView;panels={}")
// Reuse every admission check and the original expiry/recording notice logic.
js=replace(js,'dataTimer=setInterval(tick,1200);poll=setInterval(async()=>{const at=epoch;',`startVisitTimers()}
function startVisitTimers(){clearInterval(dataTimer);clearInterval(poll);dataTimer=setInterval(tick,1200);poll=setInterval(checkVisit,5000)}
async function checkVisit(){const at=epoch;`)
js=replace(js,"'The resident ended this visit.')}},5000)}","'The resident ended this visit.')}}")
js=replace(js,'// A persisted return reuses this JS heap. A closed viewer cannot be ticked','// Revalidate a suspended visit before revealing any room content. Calls')
js=replace(js,'// back to life. Drop its UI and recheck the same visit before remounting.','// and time-limited call reads keep their existing close/remount lifecycle.')
js=replace(js,"  clearData();grant=null;\n  cachedVisit=",`  if(!resume.ended&&!callReadEnabled(grant)&&!callDialog.open&&roomView&&grant){
   document.body.classList.add('visit-suspended')
   clearInterval(dataTimer);clearInterval(poll)
   roomView.pause()
   cachedVisit={...resume,epoch,keep:true}
   status('Connecting')
   return
  }
  clearData();grant=null;
  cachedVisit=`)
js=replace(js,'function clearData(){',"function clearData(){document.body.classList.remove('visit-suspended');")
js=replace(js,"  const ended=prior.ended&&callReadEnabled(g);",`  if(prior.keep&&grant&&g.grantId===grant.grantId&&g.fixture===grant.fixture&&g.preset===grant.preset&&
      g.accessExpires===grant.accessExpires&&JSON.stringify(g.capabilities)===JSON.stringify(grant.capabilities)){
    grant=g
    syncCallRecordingNotice()
    status(g.fixture?'Demo visit':'Connected',!g.fixture)
    roomView.setView(view)
    document.body.classList.remove('visit-suspended')
    startVisitTimers()
    tick()
    return
  }
  const ended=prior.ended&&callReadEnabled(g);`)
js=replace(js,"if(cachedVisit&&!document.hidden)void showVisit();else roomView?.visibilityChanged()", "if(cachedVisit){if(!document.hidden)void showVisit()}else roomView?.visibilityChanged()")
const guestCSS=previous['guest.css'].replaceAll('#68c489','var(--state)').replaceAll('#f17878','var(--alert)').replaceAll('#b42d35','var(--alert)').replaceAll('#67a5ff','var(--brand-primary)')
const files={'index.html':html,'guest.mjs':js,'guest.css':guestCSS+'\n'+ui('visit.css')}
mkdirSync(resolve(to))
const receipts=[]
for(const [path,value] of Object.entries(files)){
 writeFileSync(join(to,path),value,{flag:'wx'})
 receipts.push({path,before:hash(previous[path]),after:hash(value)})
}
writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2))
console.log('Guest static changes',receipts.map(r=>r.path).join(', '))
