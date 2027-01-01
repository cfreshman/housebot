const gallery=document.getElementById('station-kiosk2-gallery'),grid=document.getElementById('kiosk2-grid'),count=document.getElementById('kiosk2-count')
const dialog=document.getElementById('kiosk2-detail'),detailImage=document.getElementById('kiosk2-image')
const date=new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'})
const node=(tag,text,cls)=>{const el=document.createElement(tag);if(text)el.textContent=text;if(cls)el.className=cls;return el}
const url=id=>'/api/kiosk2/frame?'+new URLSearchParams({id})
const readDisplayState=key=>{try{return JSON.parse(localStorage.getItem(key)||'null')}catch{return null}}
const writeDisplayState=(key,value)=>{try{localStorage.setItem(key,JSON.stringify(value))}catch{}}
const stateKey='th.station.kiosk2.display.v1';let saved=readDisplayState(stateKey)||{},restored=false;let timer,request,lastSignature;let selectedId=null;function store(){writeDisplayState(stateKey,{id:selectedId,scroll:gallery.scrollTop,detailScroll:dialog.scrollTop})};gallery.addEventListener('scroll',()=>{if(restored&&!gallery.hidden)store()},{passive:true});dialog.addEventListener('scroll',()=>{if(dialog.open)store()},{passive:true});dialog.addEventListener('close',()=>{selectedId=null;store()})
function detail(r,restoreScroll=0){selectedId=r.id;document.getElementById('kiosk2-title').textContent=r.title;document.getElementById('kiosk2-date').textContent=date.format(new Date(r.displayedAt));detailImage.alt=r.title;detailImage.src=url(r.id);if(!dialog.open)dialog.showModal();requestAnimationFrame(()=>{dialog.scrollTop=restoreScroll;store()})}
async function refresh(){
 if(gallery.hidden)return
 request?.abort();const c=new AbortController();request=c
 try{
  const res=await fetch('/api/kiosk2',{signal:c.signal,cache:'no-store'});if(!res.ok)throw Error('Archive unavailable')
  const {items}=await res.json();if(c.signal.aborted)return
  count.textContent=items.length+' archived displayed '+(items.length===1?'frame':'frames')
  const signature=JSON.stringify(items);if(signature===lastSignature)return;lastSignature=signature
  const fragment=document.createDocumentFragment()
  items.forEach((r,i)=>{const card=node('button','','object-card');card.type='button'
   const cover=node('div','','object-card-cover'),img=node('img');img.alt=r.title;img.loading=i<3?'eager':'lazy';img.decoding='async';img.src=url(r.id)
   cover.append(img);card.append(cover,node('strong',r.title),node('small',(i===0?'Latest · ':'')+date.format(new Date(r.displayedAt))))
   card.addEventListener('click',()=>detail(r));fragment.append(card)})
  if(!items.length)fragment.append(node('p','Archived artwork will appear here.','object-empty'))
  grid.replaceChildren(fragment);if(!restored){restored=true;requestAnimationFrame(()=>{gallery.scrollTop=Math.max(0,Number(saved.scroll)||0);const item=items.find(x=>x.id===saved.id);if(item&&!gallery.hidden)detail(item,Math.max(0,Number(saved.detailScroll)||0));else store()})}
 }catch{if(!c.signal.aborted)count.textContent='Artwork archive unavailable'}
 finally{if(!c.signal.aborted&&!gallery.hidden)timer=setTimeout(refresh,15000)}
}
gallery.addEventListener('station-gallery-change',()=>{clearTimeout(timer);request?.abort();if(gallery.hidden){if(dialog.open)dialog.close()}else void refresh()})

if(!gallery.hidden)void refresh();
