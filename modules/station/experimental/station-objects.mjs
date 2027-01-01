const gallery=document.getElementById('station-object-gallery')
const search=document.getElementById('object-search')
const grid=document.getElementById('object-grid')
const count=document.getElementById('object-count')
const filter=document.createElement('label');filter.className='object-failure-filter'
const failedToggle=document.createElement('input');failedToggle.type='checkbox';failedToggle.name='show-failed'
filter.append(failedToggle,document.createTextNode('Show failed'));search.after(filter)
const versionFilter=document.createElement('label');versionFilter.className='object-version-filter'
const versionSelect=document.createElement('select');versionSelect.setAttribute('aria-label','Generation version')
for(const [value,label] of [['all','All versions'],['current','Current version'],['exact-view-repair-v1','Exact-view repair v1'],['measured-angle-v3','Measured-angle v3'],['blocking-repair','Earlier blocking repair'],['unknown','Unknown version']]){const o=document.createElement('option');o.value=value;o.textContent=label;versionSelect.append(o)}
versionFilter.append(versionSelect);filter.after(versionFilter)
const dialog=document.getElementById('object-detail')
const title=document.getElementById('object-title')
const stage=document.getElementById('object-stage')
const views=document.getElementById('object-views')
const description=document.getElementById('object-description')
const previewStatus=document.getElementById('object-preview-status')
const readDisplayState=key=>{try{return JSON.parse(localStorage.getItem(key)||'null')}catch{return null}}
const writeDisplayState=(key,value)=>{try{localStorage.setItem(key,JSON.stringify(value))}catch{}}
const stateKey='th.station.objects.display.v1',saved=readDisplayState(stateKey)||{};let restored=false,activeDetail=null,activeImage=null,activeCamera=null,restoringDetail=false,activePrompt=false;
 if(typeof saved.query==='string')search.elements.q.value=saved.query.slice(0,400);failedToggle.checked=saved.failed===true;if([...versionSelect.options].some(o=>o.value===saved.version))versionSelect.value=saved.version;
 function store(){writeDisplayState(stateKey,{query:search.elements.q.value.slice(0,400),failed:failedToggle.checked,version:versionSelect.value,scroll:gallery.scrollTop,detail:activeDetail?{...activeDetail,image:activeImage,camera:activeCamera,promptOpen:activePrompt,scroll:dialog.scrollTop}:null})}
 gallery.addEventListener('scroll',()=>{if(restored&&!gallery.hidden)store()},{passive:true});dialog.addEventListener('scroll',()=>{if(dialog.open&&!restoringDetail)store()},{passive:true});search.elements.q.addEventListener('input',()=>{if(restored)store()});
 let catalogueRequest,detailRequest,modelRequest,viewer,lastQuery=null,lastCards=null
const date=new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',year:'numeric'})

function node(tag,text,className){
 const element=document.createElement(tag)
 if(text)element.textContent=text
 if(className)element.className=className
 return element
}
const endpoint=(path,params)=>'/api/objects'+path+'?'+new URLSearchParams(params)
const media=(id,name,failed=false)=>endpoint(failed?'/failure-media':'/media',{id,name})
async function json(url,signal){
 const response=await fetch(url,{signal})
 if(!response.ok)throw Error('Archive request failed')
 return response.json()
}
function sourceImage(id,name,{lazy=false,alt='',failed=false}={}){
 const image=node('img')
 image.alt=alt;image.decoding='async'
 if(lazy)image.loading='lazy'
 image.src=media(id,name,failed)
 return image
}
function objectTitle(item){return item.name||item.title||'Archived object'}
function objectDate(value){
 const time=new Date(value??NaN)
 return Number.isFinite(time.valueOf())?date.format(time):''
}
// Grid loads only the cached final-model frame, never the GLB or source art.
function thumbnail(item,cover){
 const ref=item.thumbnail;if(!ref){cover.textContent=item.failed?'No saved image':'3D preview unavailable';return}
 if(item.failed){const image=sourceImage(item.id,ref.name,{lazy:true,alt:objectTitle(item)+' failure preview',failed:true});cover.replaceChildren(image);return}
 const img=node('img');img.alt=objectTitle(item)+' - 3D render';img.decoding='async';img.loading='lazy';
 img.addEventListener('error',()=>{if(cover.isConnected)cover.textContent='3D preview unavailable'},{once:true});
 img.src=endpoint('/thumbnail',{id:item.id,modelSha256:ref.modelSha256,sourceSha256:ref.sourceSha256});cover.replaceChildren(img)
}

async function browse(){
 catalogueRequest?.abort()
 const controller=new AbortController();catalogueRequest=controller
 const query=search.elements.q.value.trim()
 const showFailed=failedToggle.checked,viewKey=JSON.stringify([query,showFailed,versionSelect.value]);if(viewKey!==lastQuery){grid.replaceChildren(progressCard);lastCards=null;lastQuery=viewKey}
 if(!lastCards)count.textContent=query?'Searching the archive.':'Loading the archive.'
 try{
  const data=await json(endpoint('',{q:query}),controller.signal)
  if(controller.signal.aborted)return
  const failed=showFailed?await json(endpoint('/failures',{q:query}),controller.signal):null
  if(controller.signal.aborted)return
  versionSelect.querySelector('option[value=current]').textContent='Current ('+data.currentGenerationVersion+')'
  const version=versionSelect.value==='current'?data.currentGenerationVersion:versionSelect.value
  const matchesVersion=item=>version==='all'||(item.generationVersion||'unknown')===version
  const completed=(data.items||[]).filter(matchesVersion),failedItems=(failed?.items||[]).filter(matchesVersion)
  const items=[...completed,...failedItems];if(showFailed&&!query)items.sort((a,b)=>new Date(b.at)-new Date(a.at))
  count.textContent=query?items.length+(data.semantic?' ranked results':' text matches'):completed.length+' archived '+(completed.length===1?'object':'objects')
  if(showFailed)count.textContent+=failedItems.length?' · '+failedItems.length+' failed shown':' · No failed runs found'
  const signature=JSON.stringify(items);if(signature===lastCards)return
  lastCards=signature;const cards=document.createDocumentFragment()
  for(const item of items){
   const card=node('button',null,'object-card');card.type='button';if(item.failed)card.classList.add('object-failed')
   const cover=node('div',null,'object-card-cover')
   thumbnail(item,cover)
   card.append(cover,node('strong',objectTitle(item)))
   const error=Number.isFinite(item.errorProbability)?' · '+Math.round(item.errorProbability*100)+'% error':''
   card.append(node('small',item.failed?'FAILED · '+item.stage.replaceAll('-',' '):objectDate(item.at)+error))
   card.dataset.generationVersion=item.generationVersion||'unknown';card.append(node('small',item.generationVersion==='unknown'||!item.generationVersion?'Unknown version':item.generationVersion,'object-version-tag'))
   card.addEventListener('click',()=>void openObject(item));cards.append(card)
  }
  if(!items.length)cards.append(node('p',query?'Try another description.':version==='all'?'Completed objects will appear here.':'No records for this version.','object-empty'))
  grid.replaceChildren(progressCard,cards);if(!restored){restored=true;requestAnimationFrame(()=>{gallery.scrollTop=Math.max(0,Number(saved.scroll)||0);const record=saved.detail;if(record&&typeof record.id==='string'&&!gallery.hidden){const item=items.find(x=>x.id===record.id&&!!x.failed===!!record.failed)||{id:record.id,failed:!!record.failed};void openObject(item,record)}else store()})}
 }catch{if(!controller.signal.aborted)count.textContent='Archive unavailable. Try Search again.'}
}

function clearPreview(){
 modelRequest?.abort();viewer?.dispose();viewer=null
 stage.classList.remove('is-viewset');stage.replaceChildren();previewStatus.textContent=''
}
function renderViewset(record){
 const v=record.viewset,frame=node('figure',null,'object-viewset-sheet')
 const image=sourceImage(record.id,v.sheet,{alt:'Actual painted front, right, back and left view sheet',failed:record.failed})
 const overlay=node('div',null,'object-viewset-overlay')
 for(const item of v.layout){
  const part=node('div',null,'object-viewset-quadrant');part.dataset.review=item.state
  const label=node('div',null,'object-viewset-label')
  const state=item.state==='pass'?'PASS':item.state==='fail'?'FAIL':'UNKNOWN'
  label.append(node('b',item.view+' · Exact view '+state))
  const pct=x=>Number.isFinite(x)?Math.round(x*100)+'%':null
  const metrics=[pct(item.expected)&&'Expected '+pct(item.expected),pct(item.sameOrientation)&&'Orientation '+pct(item.sameOrientation),pct(item.historicalScore)&&'Historical score '+pct(item.historicalScore)].filter(Boolean)
  if(metrics.length)label.append(node('small',metrics.join(' · ')))
  if(item.mirrorCorrection==='horizontal-flip')label.append(node('small','Original mirror match '+pct(item.originalMirrorExpected)+'; corrected + rechecked','object-mirror-match'))
  else if(pct(item.mirrorExpected)!==null)label.append(node('small','Mirror match '+pct(item.mirrorExpected),'object-mirror-match'))
  if(item.selected!==null&&item.selected!==undefined)label.append(node('small',item.selected?'Used in 3D':'Not used in 3D'))
  part.append(label);overlay.append(part)
 }
 frame.append(image,overlay);stage.classList.add('is-viewset');stage.append(frame)
 previewStatus.textContent=(v.model||'Jev review')+(v.historical?' · historical rounded decision summary':v.threshold!==null?' · threshold '+Math.round(v.threshold*100)+'%':'')+' · pass/fail from archived review'
}
function inspectFailure(record){
 const choices=record.images.filter(i=>i.name!=='thumbnail.jpg')
 const priority=['viewset/sheet.png','reconstruction/preview.png','ming.png','viewset/guide.png']
 const initial=priority.map(name=>choices.find(x=>x.name===name)).find(Boolean)||choices[0]
 const select=name=>{if(activeImage!==name){activeCamera=null}activeImage=name;clearPreview();if(!restoringDetail)store();for(const [button,image] of buttons)button.setAttribute('aria-pressed',String(image.name===name));if(name===record.viewset?.sheet){renderViewset(record);return}
  if(name)stage.append(sourceImage(record.id,name,{alt:'Saved failed-run artifact',failed:true}));else previewStatus.textContent='No image was produced before this failure.'}
 const buttons=choices.map(image=>{const button=node('button',image.label);button.type='button';views.append(button);button.addEventListener('click',()=>select(image.name));return [button,image]})
 select(choices.some(x=>x.name===activeImage)?activeImage:initial?.name)
 description.append(node('p','FAILED RUN','object-failure-heading'))
 const facts=node('dl')
 for(const [label,value] of [['Generation version',record.generationVersion||'unknown'],['Started',objectDate(record.at)],['Stage',record.stage?.replaceAll('-',' ')],['Outcome',record.terminal?.replaceAll('-',' ')],['Reason',record.reason||'No additional reason recorded']])if(value)facts.append(node('dt',label),node('dd',value))
 for(const review of record.legacyReview||[]){const parts=[Number.isFinite(review.errorProbability)?Math.round(review.errorProbability*100)+'% error':null,Number.isFinite(review.sameImageProbability)?Math.round(review.sameImageProbability*100)+'% same image':null].filter(Boolean);if(parts.length)facts.append(node('dt',review.stage.replaceAll('-',' ')),node('dd',parts.join(' · ')))}
 description.append(facts,node('p','This run did not enter the completed 3D catalogue. Available images are the actual saved intermediate outputs.','object-caption'))
}
function inspect(record){
 if(record.failed){inspectFailure(record);return}
 const choices=record.conditioning?.mode==='image-first-mlx-pbr'?[['3D model',null],['Reference image','ming.png'],...record.conditioning.paintImages.map(image=>['Paint '+image.azimuth+'°',image.name])]:[['3D model',null],...(record.viewset?[['Painted views',record.viewset.sheet],...(record.viewset.originalSheet?[['Original painted views',record.viewset.originalSheet]]:[])]:[['Front image','ming.png'],['Back image','opposite.png']].filter(([,name])=>record.sourceImages.some(image=>image.name===name)))]
 function select(name){
  if(activeImage!==name)activeCamera=null;activeImage=name;clearPreview();if(!restoringDetail)store()
  for(const [button,source] of buttons)button.setAttribute('aria-pressed',String(source===name))
  if(name&&name===record.viewset?.sheet){renderViewset(record);return}
  if(name){stage.append(sourceImage(record.id,name,{alt:'Source image for the archived object'}));return}
  const controller=new AbortController();modelRequest=controller
  previewStatus.textContent='Loading 3D model…'
  void (async()=>{
   try{
    const [{loadKiosk3dModel,createKiosk3dViewer,disposeKiosk3dObject},{OrbitControls}]=await Promise.all([
     import('/kiosk3d-viewer.mjs'),import('three/addons/controls/OrbitControls.js')])
    const response=await fetch(media(record.id,record.model.name),{signal:controller.signal})
    if(!response.ok)throw Error('Model unavailable')
    const buffer=await response.arrayBuffer()
    if(buffer.byteLength!==record.model.bytes)throw Error('Incomplete model')
    const pivot=await loadKiosk3dModel(buffer,{retryImageTexture:true})
    if(controller.signal.aborted){disposeKiosk3dObject(pivot);return}
    const canvas=node('canvas');canvas.setAttribute('aria-label','Interactive 3D preview');stage.append(canvas)
    let ctl=null,cam=null;viewer=createKiosk3dViewer({canvas,host:stage,pivot,fps:30,preserveCameraOnResize:true,createControls(camera,element){
     const controls=new OrbitControls(camera,element)
     controls.enablePan=false;controls.minDistance=1.4;controls.maxDistance=12;ctl=controls;cam=camera;controls.addEventListener('end',()=>{activeCamera={position:camera.position.toArray(),target:controls.target.toArray()};store()});
     return controls
    }})
    viewer.start();if(activeCamera&&cam&&ctl&&[activeCamera.position,activeCamera.target].every(v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite))){cam.position.fromArray(activeCamera.position);ctl.target.fromArray(activeCamera.target);ctl.update()}previewStatus.textContent='Drag to turn · Scroll to zoom'
   }catch{if(!controller.signal.aborted){stage.replaceChildren();previewStatus.textContent='3D preview unavailable. You can still view the source image.'}}
  })()
 }
 const buttons=choices.map(([label,name])=>{
  const button=node('button',label);button.type='button';views.append(button)
  button.addEventListener('click',()=>select(name));return [button,name]
 })
 select(choices.some(([,name])=>name===activeImage)?activeImage:null)
 description.append(node('p',record.caption,'object-caption'))
 const facts=node('dl')
 for(const [label,value] of [['Generation version',record.generationVersion||'unknown'],['Archived',objectDate(record.at)],['Idea model',record.ideaModel],['Image model',record.imageModel],['Reconstruction',record.reconstruction],['Caption source',record.captionSource]]){
  if(value)facts.append(node('dt',label),node('dd',value))
 }
 description.append(facts)
 if(record.prompt){const prompt=node('details');prompt.open=activePrompt;prompt.addEventListener('toggle',()=>{activePrompt=prompt.open;if(!restoringDetail)store()});prompt.append(node('summary','Generation prompt'),node('p',record.prompt));description.append(prompt)}
 const download=node('a','Download GLB');download.href=media(record.id,record.model.name);download.download=record.model.name
 description.append(download)
}
async function openObject(item,restore=null){
 activeDetail={id:item.id,failed:!!item.failed};activeImage=restore?.image??null;activeCamera=restore?.camera??null;activePrompt=restore?.promptOpen===true;restoringDetail=!!restore;
 detailRequest?.abort();clearPreview()
 const controller=new AbortController();detailRequest=controller
 title.textContent=objectTitle(item);views.replaceChildren();description.replaceChildren();previewStatus.textContent='Opening archive record…'
 if(!dialog.open)dialog.showModal();if(!restore)store()
 try{
  const record=await json(endpoint(item.failed?'/failure-detail':'/detail',{id:item.id}),controller.signal)
  if(!controller.signal.aborted){inspect(record);requestAnimationFrame(()=>{dialog.scrollTop=Math.max(0,Number(restore?.scroll)||0);restoringDetail=false;store()})}
 }catch{if(!controller.signal.aborted)previewStatus.textContent='This archive record is unavailable.'}
}

search.addEventListener('submit',event=>{event.preventDefault();store();void browse()})
failedToggle.addEventListener('change',()=>{store();void browse()})
versionSelect.addEventListener('change',()=>{store();void browse()})
search.elements.q.addEventListener('search',()=>{if(!search.elements.q.value)void browse()})
function onObjectBackdrop(event){
 if(event.target!==dialog)return false
 const {left,right,top,bottom}=dialog.getBoundingClientRect()
 return event.clientX<left||event.clientX>right||event.clientY<top||event.clientY>bottom
}
let backdropDown=false
dialog.addEventListener('pointerdown',event=>{backdropDown=onObjectBackdrop(event)})
dialog.addEventListener('click',event=>{if(backdropDown&&onObjectBackdrop(event))dialog.close();backdropDown=false})
dialog.addEventListener('close',()=>{backdropDown=false;detailRequest?.abort();clearPreview();activeDetail=null;activeImage=null;activeCamera=null;activePrompt=false;restoringDetail=false;store()})
gallery.addEventListener('station-gallery-change',()=>{
 if(gallery.hidden){catalogueRequest?.abort();stopProgress();if(dialog.open)dialog.close();return}
 void browse();startProgress()
})


// A single pinned live card; archive thumbnails/search and detail stay unchanged.
const progressCard=node('section',null,'object-live-card')
progressCard.setAttribute('aria-label','Current Kiosk 3D generation')
let progressTimer,progressRequest,progressValue,progressImagesKey='',progressRun=null,progressCompletion=null
const liveHeader=node('div',null,'object-live-header')
const liveBadge=node('span','LIVE GENERATION','object-live-badge')
const liveAge=node('time',null,'object-live-age')
liveHeader.append(liveBadge,liveAge)
const liveName=node('h3','Kiosk 3D','object-live-name')
const liveVisual=node('div',null,'object-live-visual')
const livePhase=node('div',null,'object-live-phase')
const liveRail=node('div',null,'object-live-rail')
const liveMeasured=node('div',null,'object-live-measured')
const liveBar=node('div',null,'object-live-bar')
const liveFill=node('span');liveBar.append(liveFill)
const liveClock=node('div',null,'object-live-clock')
progressCard.append(liveHeader,liveName,liveVisual,livePhase,liveRail,liveMeasured,liveBar,liveClock)
const phases=[
 ['Concept',['neutrino']],['Shape',['shape-sample','shape-decode','orthographic']],
 ['Paint',['ming-viewset','ming-primary','ming-opposite']],['Check',['viewset-review','background-mask']],
 ['Build',['hunyuan2mv','hunyuan-2mv']],['Render',['turntable','holding-current-display','displayed']]
]
const labels={'mlx-shape':'Hunyuan MLX · shape','mlx-paint':'Hunyuan MLX · PBR paint',neutrino:'Neutrino · concept','shape-sample':'Shape · sampling','shape-decode':'Shape · decoding',orthographic:'Shape · orthographic views','ming-viewset':'Ming · painting views','ming-primary':'Ming · front image','ming-opposite':'Ming · back image','viewset-review':'Jev · reviewing views','background-mask':'Preparing reconstruction',hunyuan2mv:'Hunyuan · reconstructing','hunyuan-2mv':'Hunyuan · reconstructing',turntable:'Rendering turntable','holding-current-display':'Ready to publish',displayed:'Completed',paused:'Generation paused','scheduled-wait':'Waiting for next generation',failed:'Generation failed','viewset-rejected':'Viewset rejected'}
function duration(ms){if(!Number.isFinite(ms)||ms<0)return '—';const s=Math.floor(ms/1000);return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')}
function updateProgressTime(){
 const p=progressValue
 if(!p?.available){liveAge.textContent='';liveClock.textContent='';return}
 const now=Date.now(),age=Math.max(0,now-p.receivedAt),time=p.stale?Math.min(p.observedAt,now):now
 liveAge.textContent=p.stale?'Last update '+duration(age)+' ago':p.active?'LIVE':'STATUS'
 liveClock.textContent=p.active&&p.startedAt?'Elapsed '+duration(time-p.startedAt)+(p.phaseAt?'  ·  Stage '+duration(time-p.phaseAt):''):''
}
function renderProgress(p){
 progressValue=p;const active=!!p?.active&&p.available,live=active&&!p.stale
 progressCard.classList.toggle('is-live',live);progressCard.classList.toggle('is-stale',!!p?.stale)
 liveBadge.textContent=active?'LIVE GENERATION':'KIOSK 3D'
 liveName.textContent=p?.name||'Current generation'
 const images=p?.previews||{},keys=Object.keys(images)
 // Replace images only when the actual source bytes change.
 const imageKey=JSON.stringify(images)
 if(imageKey!==progressImagesKey){
  progressImagesKey=imageKey;liveVisual.replaceChildren()
  for(const key of ['shape','paint','render'])if(images[key]){
   const frame=node('figure',null,'object-live-frame');frame.dataset.previewRole=key;const img=node('img');img.alt={shape:'Actual rough shape views',paint:'Actual painted views',render:'Actual reconstructed preview'}[key]
   img.src='data:image/jpeg;base64,'+images[key];frame.append(img,node('figcaption',{shape:'SHAPE',paint:'PAINT',render:'3D MODEL'}[key]));liveVisual.append(frame)
  }
 }
 liveVisual.hidden=!keys.length
 const paintLabel=liveVisual.querySelector('[data-preview-role=paint] figcaption');if(paintLabel)paintLabel.textContent=p.phase==='viewset-review'?'PAINT · REVIEW PENDING':'PAINT · IN PROGRESS'
 livePhase.textContent=!p?.available?'Waiting for generation status':p.stale?'Connection stale · '+(labels[p.phase]||p.phase):p.phase==='neutrino'&&p.turn===2?'Neutrino · view descriptions':p.generationVersion==='image-first-mlx-pbr-v1'&&p.phase==='ming-primary'?'Ming · reference image':labels[p.phase]||p.phase.replaceAll('-',' ')
 const rail=p?.generationVersion==='image-first-mlx-pbr-v1'?[['Concept',['neutrino']],['Image',['ming-primary']],['Shape',['mlx-shape']],['Paint',['mlx-paint']],['Render',['turntable','holding-current-display','displayed']]]:phases
 const index=rail.findIndex(([,states])=>states.includes(p?.phase))
 liveRail.replaceChildren()
 for(const [i,[label]] of rail.entries()){const step=node('span',label,'object-live-step');if(active&&index>=0)step.dataset.state=i<index?'done':i===index?'active':'pending';liveRail.append(step)}
 const m=active?p.measured:null
 liveMeasured.hidden=!m;liveBar.hidden=!m
 liveMeasured.textContent=m?m.current+' / '+m.total+' '+m.unit:''
 liveFill.style.width=m?(m.current/m.total*100)+'%':'0%'
 updateProgressTime()
 if(p?.available&&p.phase==='displayed'&&p.id&&p.id!==progressCompletion){progressCompletion=p.id;if(progressRun===p.id&&!gallery.hidden)void browse()}
 if(p?.available&&p.id){if(progressRun&&progressRun!==p.id&&!gallery.hidden)void browse();progressRun=p.id}
}
async function pollProgress(){
 if(gallery.hidden)return
 progressRequest?.abort();const c=new AbortController();progressRequest=c
 try{const p=await json('/api/objects/progress',c.signal);if(!c.signal.aborted)renderProgress(p)}catch{if(!c.signal.aborted)renderProgress(progressValue?.available?{...progressValue,stale:true}:{available:false})}
 finally{if(!c.signal.aborted&&!gallery.hidden)progressTimer=setTimeout(pollProgress,5000)}
}
function startProgress(){clearTimeout(progressTimer);if(!progressCard.isConnected)grid.prepend(progressCard);if(!progressValue)renderProgress({available:false});void pollProgress()}
function stopProgress(){clearTimeout(progressTimer);progressRequest?.abort()}
setInterval(()=>{if(!gallery.hidden)updateProgressTime()},1000)

if(!gallery.hidden){void browse();startProgress()}
