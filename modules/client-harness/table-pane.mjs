import {tableSnapshot,tableQuery,tableBounds,tableCamera,cameraOrigin,screenToWorld,zoomCamera,itemAttachment,regionAttachment,tableBackground,tableGrid} from './table-data.mjs'
// Real read-only viewer component. The owning workspace supplies the authorized
// snapshot, media resolver, camera storage, and existing composer callback.
// This module neither creates network routes nor sends messages.
const ns='http://www.w3.org/2000/svg'
function icon(path){const s=document.createElementNS(ns,'svg');s.setAttribute('viewBox','0 0 24 24');s.setAttribute('aria-hidden','true');const p=document.createElementNS(ns,'path');p.setAttribute('d',path);p.setAttribute('fill','none');p.setAttribute('stroke','currentColor');p.setAttribute('stroke-width','1.8');p.setAttribute('stroke-linejoin','round');p.setAttribute('stroke-linecap','round');s.append(p);return s}
const paths={close:'M6 6l12 12M18 6L6 18',search:'M15.5 15.5l5 5 M10.5 17a6.5 6.5 0 1 1 0-13 6.5 6.5 0 0 1 0 13',select:'M9 4H4v5 M15 4h5v5 M20 15v5h-5 M9 20H4v-5 M10.5 4h3 M20 10.5v3 M13.5 20h-3 M4 13.5v-3',home:'M3 10l9-7 9 7 M6 9v11h4v-6h4v6h4V9'}
const el=(tag,cls='',label='')=>{const n=document.createElement(tag);n.className=cls;n.textContent=label;return n}
const button=(label,cls,action,name)=>{const n=el('button',cls,name?'':label);n.type='button';n.setAttribute('aria-label',label);if(name)n.append(icon(paths[name]));n.onclick=action;return n}
const safeImage=url=>typeof url==='string'&&(url.startsWith('blob:')||/^data:image\/(?:png|jpeg|webp|gif);base64,/.test(url))
const tint=n=>n.color||(n.kind==='note'?'#fff0b1':n.kind==='document'?'#fff':'#f7f5eb')
// atlas1 assets only describe local navigation. No content-supplied code or URLs.
function atlasItem(n){
 const m=/^atlas1:(cover|route|section|entry|project|portal):(\d{1,3}):(\d{1,3}):([a-z0-9-]{1,48})$/.exec(n.asset||'')
 if(!m||n.kind==='image')return
 return {role:m[1],group:Number(m[2]),order:Number(m[3]),key:m[4]}
}
const two=i=>String(i).padStart(2,'0')
function atlasStamp(id){
 const s=document.createElementNS(ns,'svg')
 s.setAttribute('viewBox','0 0 100 100');s.classList.add('atlasStamp');s.setAttribute('aria-hidden','true')
 const put=(tag,attrs)=>{const g=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))g.setAttribute(k,v);s.append(g);return g}
 const line=d=>put('path',{d,fill:'none',stroke:'currentColor','stroke-width':4,'stroke-linecap':'round','stroke-linejoin':'round'})
 const dot=(x,y,r,opacity=1)=>put('circle',{cx:x,cy:y,r,opacity,fill:'currentColor'})
 const ring=(x,y,r)=>put('circle',{cx:x,cy:y,r,fill:'none',stroke:'currentColor','stroke-width':3})
 switch(id){
 case 'greeter':ring(38,47,31);ring(63,52,31);dot(38,43,5);dot(64,43,5);line('M38 58 Q50 70 64 58');break
 case 'iii':for(let i=0;i<20;i++){const a=i*2.39996,r=10+7.8*Math.sqrt(i);dot(50+Math.sin(a)*r,50+Math.cos(a)*r,i%4===0?6:3.2,.5+(i%3)*.25)}break
 case 'donate':line('M23 35H77V84H23Z M20 27H80 M50 72Q20 52 41 48Q46 47 50 52Q55 46 61 48Q80 53 50 72Z');dot(50,12,9);break
 case 'webcast':for(let i=0;i<13;i++){const h=[6,11,26,14,34,21,39,15,29,18,10,19,6][i];line('M'+(8+7*i)+' '+(50-h)+'v'+(2*h))}break
 case 'bitspace':line('M50 5 83 82 50 65 17 82Z M43 76 50 93 57 76');dot(84,25,4);dot(13,42,3);break
 case 'pangaea':case 'logcal':ring(50,50,41);line('M9 50H91 M50 9C17 23 17 77 50 91 M50 9C83 23 83 77 50 91 M18 25Q50 42 82 25 M18 75Q50 58 82 75');break
 case 'postco':line('M9 24H91V78H9Z M9 24 50 57 91 24 M10 76 36 48 M90 76 64 48');break
 case 'embeds':line('M31 23 6 50 31 77 M69 23 94 50 69 77 M58 12 42 88');break
 case 'sheet':for(let i=0;i<4;i++){dot(19,22+18*i,4);line('M32 '+(22+i*18)+'H'+[80,64,88,49][i])}break
 case 'library':line('M50 26Q30 13 8 18V75Q29 70 50 84Q71 70 92 75V18Q70 13 50 26V84 M18 31L38 35 M18 44L38 48 M62 35L82 31 M62 48L82 44');break
 case 'turtle':ring(50,50,15);for(let i=0;i<6;i++){const a=i*Math.PI/3;line('M'+(50+16*Math.cos(a))+' '+(50+16*Math.sin(a))+'L'+(50+32*Math.cos(a))+' '+(50+32*Math.sin(a)));dot(50+38*Math.cos(a),50+38*Math.sin(a),6)}break
 default:for(let i=0;i<9;i++){const x=9+i%3*29,y=9+Math.floor(i/3)*29;if(i===4)dot(x+12,y+12,10);else put('rect',{x,y,width:23,height:23,rx:4,fill:'currentColor',opacity:[.3,.7,1,.9,1,.5,.75,.45,.9][i]})}
 }
 return s
}
function atlasStyle(card,n,a){
 const {role,group,order,key}=a
 if(role==='entry'&&order===1)card.dataset.lead=''
 card.classList.add('atlasObject','atlas-'+role)
 card.style.setProperty('--atlas-tone',n.color||'#abcddd')
 const tag=card.querySelector('.tableKind'),preview=card.querySelector('.tablePreview')
 if(role==='cover'){
   tag.textContent=(group?'PROJECT  '+two(group):'PORTFOLIO')+'   /   '+order+(group?' NOTES':' PROJECTS')
   card.append(atlasStamp(key))
 }else if(role==='section')tag.textContent=two(group)+'   /   '+order+' NOTES'
 else if(role==='entry')tag.textContent=two(group)+'  /  '+two(order)
 else{
   tag.textContent=role==='portal'?'ATLAS':two(group)
   card.append(el('span','atlasPointer',role==='portal'?'←':'↗'))
   if(role==='route')card.append(el('span','atlasTotal',order+' notes'))
 }
 preview.textContent=n.body.split('\n')[0]
 card.querySelector('.tableAuthor').remove()
}
export function createTablePane({host,readSnapshot,readItem,searchItems,loadCamera,saveCamera,onAttach,resolveImage=async()=>null,notice=()=>{},onOpenTable=()=>{},onBackToDirectory=null,loadDisplayState,saveDisplayState}){
 let restoringDisplay=false,data=null,cam=null,mode='table',region=null,selecting=false,gesture=null,selected=null,disposed=false,generation=0,dragSave,touched=false
 let itemReadGeneration=0,searchGeneration=0
 const pointers=new Map(),root=el('section','workTable'),viewport=el('div','tableViewport'),world=el('div','tableWorld'),rect=el('div','tableSelection')
 rect.hidden=true;viewport.append(world,rect)
 const top=el('div','tableFloatTop'),search=button('Search table','tableSearchPill',openSearch,'search');search.append(el('span','','Search table'))
 const select=button('Select region','tableRound',()=>{selecting=!selecting;region=null;drawSelection();state()},'select')
 top.append(search);if(typeof onAttach==='function')top.append(select);viewport.append(top)
 const tableHeading=el('div','tableHeading');if(onBackToDirectory){tableHeading.append(button('‹ Tables','tableBack',onBackToDirectory),el('strong','tableHeadingName'));root.append(tableHeading)}
 const nav=el('div','tableNavigation'),zoom=el('div','tableZoom'),scaleText=el('span')
 zoom.append(button('−','',()=>zoomAt(.8)),scaleText,button('+','',()=>zoomAt(1.25)))
 nav.append(zoom,button('Return home','tableRound',()=>{cam=cameraOrigin(viewport.clientWidth);region=null;selecting=false;redraw();commit()},'home'))
 viewport.append(nav)
 const tray=el('div','tableSelectTray'),count=el('span'),actions=el('div')
 actions.append(button('Attach selection','tablePrimary',()=>{if(data&&region)attach(regionAttachment(data.id,region))}),button('Attach snip','',snip),button('×','tableClear',()=>{region=null;selecting=false;drawSelection();state()}))
 tray.append(count,actions);tray.hidden=true;viewport.append(tray)
 const status=el('p','tableStatus');status.setAttribute('aria-live','polite');viewport.append(status)
 const finder=el('section','tableFind'),findbar=el('div','tableFindBar'),field=el('input');field.type='search';field.placeholder='Search table';field.setAttribute('aria-label','Search table')
 const searchField=el('label','tableSearchPill');searchField.append(icon(paths.search),field);findbar.append(searchField,button('Close search','tableRound',back,'close'));finder.append(findbar)
 const caption=el('p','tableFindCaption'),results=el('div','tableResults');finder.append(caption,results);field.oninput=()=>{drawResults();rememberDisplay()}
 const display=el('section','tableDisplay'),paper=el('article','tablePaper'),title=el('h2'),picture=el('figure'),body=el('div','tableFullText'),credit=el('p','tableCredit'),bottom=el('div','tableDisplayActions')
 paper.append(title,picture,body,credit);if(typeof onAttach==='function')bottom.append(button('Attach to chat','',()=>{if(data&&selected)attach(itemAttachment(data.id,selected))}));bottom.append(button('Close item','tableRound',back,'close'));display.append(paper,bottom)
 root.append(viewport,finder,display);host.append(root);finder.hidden=true;display.hidden=true
 function rememberDisplay(){if(!data||restoringDisplay||!saveDisplayState)return;saveDisplayState(data.id,{mode,itemId:mode==='display'?selected?.id:null,query:mode==='search'?field.value.slice(0,400):'',scroll:mode==='display'?display.scrollTop:mode==='search'?finder.scrollTop:0,paperScroll:mode==='display'?paper.scrollTop:0});}
 function changeView(next){mode=next;viewport.hidden=next!=='table';finder.hidden=next!=='search';display.hidden=next!=='display';rememberDisplay()}
 for(const target of [display,paper,finder])target.addEventListener('scroll',rememberDisplay,{passive:true});
 function state(){select.setAttribute('aria-pressed',String(selecting));viewport.toggleAttribute('data-selecting',selecting);nav.hidden=!!region;status.textContent=selecting?'Drag to surround items':!data?'Loading table.':data.items.length?'':'The table is empty.'}
 function redraw(){if(!cam||!viewport.clientWidth)return;const s=cam.scale,tx=viewport.clientWidth/2-cam.x*s,ty=viewport.clientHeight/2-cam.y*s;world.style.transform='translate('+tx+'px,'+ty+'px) scale('+s+')';viewport.style.backgroundSize=(18*s)+'px '+(18*s)+'px';viewport.style.backgroundPosition=tx+'px '+ty+'px';world.classList.toggle('far',s<.55);drawAtlas(s,tx,ty);scaleText.textContent=Math.round(s*100)+'%';drawSelection();state()}
 function commit(){if(!cam||!data)return;touched=true;Promise.resolve(saveCamera?.((atlasMap.hidden?'':'atlas1/')+data.id,{...cam})).catch(()=>{})}
 function scheduleSave(){clearTimeout(dragSave);dragSave=setTimeout(commit,150)}
 function drawSelection(){rect.hidden=!region;tray.hidden=!region;if(!region||!cam)return;const s=cam.scale;rect.style.left=viewport.clientWidth/2+(region.x1-cam.x)*s+'px';rect.style.top=viewport.clientHeight/2+(region.y1-cam.y)*s+'px';rect.style.width=(region.x2-region.x1)*s+'px';rect.style.height=(region.y2-region.y1)*s+'px';const n=tableQuery(data?.items||[],{bounds:region}).length;count.textContent=n+' '+(n===1?'item':'items')+' in selection'}
 async function populateImage(container,n){container.replaceChildren();if(n.kind!=='image'||!n.asset)return;const url=await resolveImage(n).catch(()=>null);if(disposed||!container.isConnected)return;if(!safeImage(url)){container.textContent='Image unavailable';return}const img=el('img');img.alt=n.title;img.src=url;container.append(img)}
 // A touch release replaces the viewport with the reader. WebKit may then
 // synthesize a click on a reader control at that same point. A new pointer
 // press or keyboard activation is always a separate deliberate interaction.
 let activatedUntil=0
 root.addEventListener('pointerdown',()=>{activatedUntil=0},true)
 root.addEventListener('click',e=>{
   if(e.detail&&performance.now()<activatedUntil&&display.contains(e.target)){
     e.preventDefault();e.stopImmediatePropagation();activatedUntil=0
   }
 },true)
 const atlasLabels=el('div','atlasLabels')
 viewport.append(atlasLabels)
 const reference=el('details','atlasEvidence'),refTitle=el('summary','','Sources'),refLines=el('p','tableCredit')
 reference.append(refTitle,refLines);reference.hidden=true;paper.insertBefore(reference,credit)
 function drawAtlas(s,tx,ty){
   if(!root.classList.contains('atlasPane')){
     world.style.clipPath='';atlasLabels.replaceChildren();viewport.classList.remove('mapOverview')
     return
   }
   const w=viewport.clientWidth,h=viewport.clientHeight


   const mini=s<.31&&!selecting&&!region
   viewport.classList.toggle('mapOverview',mini)
   if(!mini){atlasLabels.replaceChildren();return}
   const labels=[]
   for(const n of data.items){
     const a=atlasItem(n)
     if(n.archived||!a||!['section','cover'].includes(a.role))continue
     const items=a.role==='cover'?data.items.filter(t=>['cover','route','project','portal'].includes(atlasItem(t)?.role)):data.items.filter(t=>atlasItem(t)?.role==='entry'&&atlasItem(t).group===a.group)
     if(!items.length)continue
     const cx=tx+s*(n.x+n.width/2),cy=ty+s*(n.y+Math.max(...items.map(t=>t.y+t.height)))/2
     if(cx<0||cy<0||cx>w||cy>h)continue
     const route=data.items.find(r=>atlasItem(r)?.role==='route'&&atlasItem(r).group===a.group)
     const title=a.role==='cover'?'Index':route?.title||n.title
     const pill=button(title,'atlasLabel',()=>{if(a.role==='cover'){cam=cameraOrigin(viewport.clientWidth);redraw();commit()}else visit(n)})
     pill.dataset.anchor=n.id
     if(a.role==='cover')pill.dataset.index=''
     pill.style.cssText='left:'+cx+'px;top:'+cy+'px;background:'+(n.color||'#fff')
     labels.push(pill)
   }
   const drawing=document.createElementNS(ns,'svg')
   drawing.classList.add('atlasMiniLinks');drawing.setAttribute('aria-hidden','true')
   const center=labels.find(l=>l.hasAttribute('data-index'))
   if(center)for(const label of labels)if(label!==center){
     const line=document.createElementNS(ns,'line')
     for(const [name,pos] of [['x1',center.style.left],['y1',center.style.top],['x2',label.style.left],['y2',label.style.top]])line.setAttribute(name,pos)
     drawing.append(line)
   }
   atlasLabels.replaceChildren(drawing,...labels)
 }
 const atlasMap=button('Map','atlasMap',()=>{
   const items=data?.items.filter(n=>!n.archived)
   if(!items?.length)return
   const left=Math.min(...items.map(n=>n.x)),right=Math.max(...items.map(n=>n.x+n.width)),top=Math.min(...items.map(n=>n.y)),bottom=Math.max(...items.map(n=>n.y+n.height))
   cam={x:(left+right)/2,y:(top+bottom)/2,scale:Math.max(.05,Math.min(.72,(viewport.clientWidth-28)/(right-left),(viewport.clientHeight-142)/(bottom-top)))}
   redraw();commit()
 })
 atlasMap.hidden=true;nav.prepend(atlasMap)
 const atlasPaths=el('div','atlasPaths')
 atlasPaths.hidden=true;paper.append(atlasPaths)
 function visit(n){
   back()
   cam={x:n.x+n.width/2,y:n.y+(viewport.clientHeight/2-72)/.72,scale:.72}
   redraw();commit()
 }
 function activate(id){
   const n=data?.items.find(t=>t.id===id&&!t.archived)
   if(!n)return
   const a=atlasItem(n)
   if(a?.role==='route'){
     const chapter=data.items.find(t=>!t.archived&&atlasItem(t)?.role==='section'&&atlasItem(t)?.group===a.group)
     if(chapter){visit(chapter);return}
   }
   if(a?.role==='section'&&cam.scale<.55){visit(n);return}
   if((a?.role==='project'||a?.role==='portal')&&data.tables.some(t=>t.id===a.key&&!t.archived&&t.id!==data.id)){
     onOpenTable(a.key);return
   }
   if(a)activatedUntil=performance.now()+700
   openItem(id)
 }
 function atlasReader(n){
   const a=atlasItem(n)
   atlasPaths.replaceChildren();atlasPaths.hidden=true;reference.hidden=true;reference.open=false;credit.hidden=false
   display.classList.toggle('atlasReader',!!a)
   display.style.setProperty('--atlas-tone',n.color||'#eee')
   if(!a)return
   const notes=data.items.filter(t=>!t.archived&&atlasItem(t)?.role==='entry').sort((a,b)=>a.z-b.z)
   const add=(label,action)=>{atlasPaths.append(button(label,'',action));atlasPaths.hidden=false}
   const at=notes.indexOf(n),next=notes[at+1]
   const target=data.items.find(t=>atlasItem(t)?.role==='project'&&atlasItem(t).group===a.group)
   if(target&&a.role==='entry')add('Open '+target.title+' ↗',()=>activate(target.id))
   if(a.role==='section'){
     for(const other of notes)if(atlasItem(other).group===a.group)add(other.title+' →',()=>openItem(other.id))
   }else if(a.role==='entry'||a.role==='cover'){
     if(next)add('Next   /   '+next.title+' →',()=>openItem(next.id))
     if(at>0)add('← '+notes[at-1].title,()=>openItem(notes[at-1].id))
   }
   const [copy,source]=n.body.split('\n\nSources\n')
   body.textContent=copy
   if(source){reference.hidden=false;refLines.textContent=source;credit.hidden=true}
   else credit.textContent=n.author
   const intro=data.items.find(t=>!t.archived&&atlasItem(t)?.role==='cover')
   if(intro)add('Back to index',()=>{back();cam=cameraOrigin(viewport.clientWidth);redraw();commit()})
   requestAnimationFrame(()=>{paper.scrollTop=0;display.scrollTop=0})
 }
 function renderItems(){if(!data)return;world.replaceChildren();for(const n of tableQuery(data.items)){
   const card=el('button','tableObject '+n.kind);card.type='button';card.dataset.item=n.id;card.setAttribute('aria-label','Read '+n.title)
   Object.assign(card.style,{left:n.x+'px',top:n.y+'px',width:n.width+'px',height:n.height+'px',zIndex:String(Math.round(n.z)),background:tint(n)})
   if(n.kind==='image'){const preview=el('figure');card.append(preview);void populateImage(preview,n)}
   card.append(el('small','tableKind',n.kind),el('b','',n.title),el('span','tablePreview',n.body),el('small','tableAuthor',n.author))
   const atlas=atlasItem(n);if(atlas)atlasStyle(card,n,atlas)
   card.onclick=e=>{if(e.detail===0)activate(n.id)};world.append(card)
 }redraw()}
 function back(){++itemReadGeneration;++searchGeneration;++generation;if(mode==='search')field.blur();changeView('table');redraw()}
 function openItem(id){const n=data?.items.find(x=>x.id===id&&!x.archived);if(!n)return;if(typeof readItem!=='function'){displayItem(n);return}const serial=++itemReadGeneration;selected=null;changeView('display');title.textContent=n.title;body.textContent='Loading item.';picture.hidden=true;picture.replaceChildren();credit.textContent='';return Promise.resolve(readItem(id)).then(full=>{if(disposed||serial!==itemReadGeneration||mode!=='display')return;if(!full||full.id!==id||full.table!==data.id)throw Error('Table item unavailable');displayItem(full)}).catch(()=>{if(!disposed&&serial===itemReadGeneration&&mode==='display')body.textContent='Could not read this item.'})}
 function displayItem(n){selected=n;changeView('display');display.dataset.kind=n.kind;display.style.background=tint(n);title.textContent=n.title;body.textContent=n.body;credit.textContent=n.author;picture.hidden=n.kind!=='image';picture.replaceChildren();if(!picture.hidden)void populateImage(picture,n);atlasReader(n)}
 function drawResults(){const q=field.value.trim(),serial=++searchGeneration;if(q&&typeof searchItems==='function'){caption.textContent='Searching table.';results.replaceChildren();void Promise.resolve(searchItems(q)).then(matches=>{if(!disposed&&serial===searchGeneration&&mode==='search')drawSearchResults(q,matches)}).catch(()=>{if(!disposed&&serial===searchGeneration)caption.textContent='Could not search this table.'});return}drawSearchResults(q,tableQuery(data?.items||[],{search:q}))}
 function drawSearchResults(q,matches){results.replaceChildren();const tables=q?(data?.tables||[]).filter(t=>t.id!==data.id&&(t.name+' '+t.description).toLowerCase().includes(q.toLowerCase())):[];caption.textContent=!data?'Loading table.':q?matches.length?matches.length+' matches':'No matching items':matches.length?'Landmarks':'No landmarks yet';if(tables.length){caption.textContent='Tables and items';results.append(el('p','tableFindCaption','Tables'));for(const t of tables)results.append(button(t.name,'tableResult',()=>onOpenTable(t.id)));if(matches.length)results.append(el('p','tableFindCaption','Items'))}for(const n of matches){const b=button(n.title,'tableResult',()=>{field.blur();changeView('table');cam={x:n.x+n.width/2,y:n.y+n.height/2,scale:Math.max(.85,cam.scale)};redraw();commit()});results.append(b)}}
 function openSearch(){changeView('search');field.value='';drawResults();field.focus();rememberDisplay()}
 function zoomAt(factor,p={x:viewport.clientWidth/2,y:viewport.clientHeight/2}){if(!cam)return;cam=zoomCamera(cam,viewport.clientWidth,viewport.clientHeight,p,factor);redraw();scheduleSave()}
 function pos(e){const r=viewport.getBoundingClientRect();return{x:e.clientX-r.left,y:e.clientY-r.top}}
 function wp(q){return screenToWorld(cam,viewport.clientWidth,viewport.clientHeight,q)}
 function pinch(){const [a,b]=pointers.values(),c={x:(a.x+b.x)/2,y:(a.y+b.y)/2};gesture={mode:'pinch',camera:{...cam},distance:Math.max(1,Math.hypot(a.x-b.x,a.y-b.y)),anchor:wp(c),moved:true};if(selecting){selecting=false;region=null}}
 viewport.addEventListener('pointerdown',e=>{
   if(!data||!cam||e.target.closest('.tableFloatTop,.tableNavigation,.tableSelectTray,.atlasLabels')||e.pointerType==='mouse'&&e.button!==0)return
   const q=pos(e);pointers.set(e.pointerId,q);viewport.setPointerCapture(e.pointerId)
   if(pointers.size===2){pinch();return}if(pointers.size>2)return
   gesture={mode:selecting?'select':'pan',point:q,camera:{...cam},item:e.target.closest('[data-item]')?.dataset.item,moved:false}
 })
 viewport.addEventListener('pointermove',e=>{
   if(!pointers.has(e.pointerId)||!gesture)return;const q=pos(e);pointers.set(e.pointerId,q)
   if(pointers.size>=2){if(gesture.mode!=='pinch')pinch();const [a,b]=pointers.values(),c={x:(a.x+b.x)/2,y:(a.y+b.y)/2},s=Math.max(.12,Math.min(4,gesture.camera.scale*Math.hypot(a.x-b.x,a.y-b.y)/gesture.distance));cam={scale:s,x:gesture.anchor.x-(c.x-viewport.clientWidth/2)/s,y:gesture.anchor.y-(c.y-viewport.clientHeight/2)/s};redraw();scheduleSave();return}
   if(!['pan','select'].includes(gesture.mode))return
   const dx=q.x-gesture.point.x,dy=q.y-gesture.point.y
   if(Math.hypot(dx,dy)>5)gesture.moved=true;if(!gesture.moved)return
   if(gesture.mode==='select'){region=tableBounds(wp(gesture.point),wp(q));drawSelection();return}
   cam={...gesture.camera,x:gesture.camera.x-dx/cam.scale,y:gesture.camera.y-dy/cam.scale};redraw();scheduleSave()
 })
 function end(e){if(!pointers.has(e.pointerId))return;pointers.delete(e.pointerId);if(!gesture)return
   if(pointers.size){if(gesture.mode==='pinch')gesture.mode='done';return}
   const g=gesture;gesture=null
   if(g.mode==='select'){selecting=false;if(!g.moved||e.type==='pointercancel')region=null;redraw();return}
   if(g.moved)commit();else if(e.type!=='pointercancel'&&g.item)activate(g.item)
 }
 viewport.addEventListener('pointerup',end);viewport.addEventListener('pointercancel',end)
 viewport.addEventListener('wheel',e=>{if(e.target.closest('.tableFloatTop,.tableNavigation,.tableSelectTray'))return;e.preventDefault();zoomAt(Math.exp(-e.deltaY*.002),pos(e))},{passive:false})
 root.addEventListener('keydown',e=>{if(e.key==='Escape'){if(mode!=='table')back();else{selecting=false;region=null;redraw()}}else if(mode==='table'&&e.key==='Home'){e.preventDefault();cam=cameraOrigin(viewport.clientWidth);redraw();commit()}})
 async function attach(value){try{await onAttach(value)}catch{notice('Could not attach this table item.')} }
 async function snip(){
   if(!data||!region)return;const b={...region},items=tableQuery(data.items,{bounds:b}),w=Math.max(1,b.x2-b.x1),h=Math.max(1,b.y2-b.y1),scale=Math.min(2,1600/Math.max(w,h))
   const c=document.createElement('canvas');c.width=Math.max(1,Math.round(w*scale));c.height=Math.max(1,Math.round(h*scale));const ctx=c.getContext('2d');if(!ctx){notice('Cannot render this view.');return}
   ctx.scale(scale,scale);ctx.translate(-b.x1,-b.y1);ctx.fillStyle=tableBackground(data.metadata?.hue);ctx.fillRect(b.x1,b.y1,w,h)
   for(const n of items){ctx.save();ctx.beginPath();ctx.rect(n.x,n.y,n.width,n.height);ctx.clip();ctx.fillStyle=tint(n);if(n.kind!=='landmark'){ctx.fillRect(n.x,n.y,n.width,n.height);ctx.strokeStyle='#272421';ctx.strokeRect(n.x,n.y,n.width,n.height)}ctx.fillStyle='#201f1b';ctx.font='bold '+(n.kind==='landmark'?30:16)+'px monospace';ctx.fillText(n.title,n.x+9,n.y+23,n.width-18)
     if(n.kind==='image'&&n.asset){try{const url=await resolveImage(n);if(!safeImage(url))throw Error();const im=new Image();im.src=url;await im.decode();const s=Math.min((n.width-18)/im.width,(n.height-36)/im.height);ctx.drawImage(im,n.x+9,n.y+30,im.width*s,im.height*s)}catch{ctx.font='13px monospace';ctx.fillText('Image unavailable',n.x+9,n.y+42,n.width-18)}}
     else{ctx.font='13px monospace';let line='',y=n.y+44;for(const word of n.body.replace(/\s+/g,' ').split(' ')){const next=line?line+' '+word:word;if(line&&ctx.measureText(next).width>n.width-18){ctx.fillText(line,n.x+9,y,n.width-18);line=word;y+=16;if(y>n.y+n.height-10)break}else line=next}if(y<=n.y+n.height-10)ctx.fillText(line,n.x+9,y,n.width-18)}ctx.restore()
   }
   try{const blob=await new Promise((ok,no)=>c.toBlob(x=>x?ok(x):no(Error('No image')),'image/png'));await attach({kind:'table-snip',blob,source:regionAttachment(data.id,b)})}catch{notice('Unable to render this selection.')}
 }
 const observer=typeof ResizeObserver==='function'?new ResizeObserver(()=>redraw()):null;observer?.observe(viewport)
 async function refresh(){try{const next=tableSnapshot(await readSnapshot());if(disposed)return;const initial=!data||data.id!==next.id;data=next;const marker=data.items.find(n=>!n.archived&&atlasItem(n)?.role==='cover');atlasMap.hidden=!marker;root.classList.toggle('atlasPane',!!marker);root.dataset.book=marker?atlasItem(marker).key:'';root.style.setProperty('--table-bg',tableBackground(data.metadata?.hue));root.style.setProperty('--table-grid',tableGrid(data.metadata?.hue));if(onBackToDirectory)tableHeading.querySelector('.tableHeadingName').textContent=data.metadata.name;if(initial){restoringDisplay=true;selected=null;region=null;selecting=false;touched=false;changeView('table');cam=cameraOrigin(viewport.clientWidth);const saved=tableCamera(await loadCamera?.((marker?'atlas1/':'')+next.id));if(saved&&!touched)cam=saved}renderItems();if(initial&&loadDisplayState){const saved=await loadDisplayState(next.id);if(saved?.mode==='display'&&typeof saved.itemId==='string'){openItem(saved.itemId)}else if(saved?.mode==='search'){changeView('search');field.value=typeof saved.query==='string'?saved.query.slice(0,400):'';drawResults()}requestAnimationFrame(()=>{if(mode==='display'){display.scrollTop=Math.max(0,Number(saved?.scroll)||0);paper.scrollTop=Math.max(0,Number(saved?.paperScroll)||0)}else if(mode==='search')finder.scrollTop=Math.max(0,Number(saved?.scroll)||0);restoringDisplay=false;rememberDisplay()})}else restoringDisplay=false;if(mode==='search')drawResults()}catch{status.textContent='Could not read the table.'}}
 function openRegion(ref){if(!data||ref?.table!==data.id||ref.kind!=='table-region')return false;region=tableBounds({x:ref.bounds.x1,y:ref.bounds.y1},{x:ref.bounds.x2,y:ref.bounds.y2});back();cam={x:(region.x1+region.x2)/2,y:(region.y1+region.y2)/2,scale:Math.max(.12,Math.min(2,(viewport.clientWidth-44)/Math.max(20,region.x2-region.x1),(viewport.clientHeight-44)/Math.max(20,region.y2-region.y1)))};redraw();commit();return true}
 const flushDisplay=()=>{if(saveDisplayState){commit();rememberDisplay()}};if(saveDisplayState)addEventListener('pagehide',flushDisplay);
 function dispose(){disposed=true;clearTimeout(dragSave);if(saveDisplayState)removeEventListener('pagehide',flushDisplay);observer?.disconnect();root.remove()}
 return {refresh,openRegion,openItem,dispose}
}
