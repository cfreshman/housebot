import {qrcode} from './qrcode-generator.mjs?v=2.0.4'
// Same exact-title/redirect resolver used by the physical Kiosk 3D display.
// Wikipedia receives only the already-public object name, never its prompt.
const descriptors=new Set('antique vintage ancient historic historical decorative ornamental wooden wood brass bronze copper ceramic terracotta porcelain iron steel silver golden stone marble carved painted miniature'.split(' '))
const suffix=new Set('figurine statue specimen model shell'.split(' '))
const fold=s=>String(s||'').toLocaleLowerCase('en').replaceAll('ß','ss').replaceAll('ς','σ')
const norm=s=>(fold(s).match(/[\p{L}\p{N}_]+/gu)||[]).join(' ')
export function titleVariants(name){
 const clean=String(name||'').trim().replace(/\s+/g,' '),words=clean.split(' '),result=[clean]
 while(words.length>1&&descriptors.has(fold(words[0]))){words.shift();result.push(words.join(' '))}
 if(words.length>1&&suffix.has(fold(words.at(-1))))result.push(words.slice(0,-1).join(' '))
 return [...new Set(result)].filter(Boolean)
}
export async function wikiQuery(params,fetcher=fetch){
 const url='https://en.wikipedia.org/w/api.php?'+new URLSearchParams({action:'query',format:'json',formatversion:2,origin:'*',...params})
 const r=await fetcher(url,{credentials:'omit',headers:{Accept:'application/json'}})
 if(!r.ok)throw Error('Wikipedia unavailable')
 const data=await r.json();if(!data.query||typeof data.query!=='object')throw Error('Wikipedia query unavailable')
 return data.query
}
function article(page){
 if(!page||page.ns!==0||page.missing||page.invalid||Object.hasOwn(page.pageprops||{},'disambiguation')||typeof page.title!=='string')return null
 try{const url=new URL(page.fullurl);if(url.protocol!=='https:'||url.hostname!=='en.wikipedia.org'||url.port||url.username||url.password||!url.pathname.startsWith('/wiki/')||url.search||url.hash)return null;return {url:url.href,title:page.title}}catch{return null}
}
export async function resolveWikipedia(name,query=wikiQuery){
 const variants=titleVariants(name)
 for(const candidate of variants){
  const q=await query({titles:candidate,redirects:1,prop:'info|pageprops',inprop:'url',ppprop:'disambiguation'})
  if(q.pages?.length!==1)continue
  const page=q.pages[0],a=article(page);if(!a)continue
  const target=norm(page.title),source=norm(candidate)
  if(target===source||q.redirects?.some(r=>norm(r.from)===source)||q.normalized?.some(r=>norm(r.from)===source&&norm(r.to)===target))return a
 }
 for(const candidate of variants){
  const q=await query({list:'search',srsearch:candidate,srnamespace:0,srlimit:8,srprop:'redirecttitle'})
  for(const row of q.search||[]){
   if(norm(row.title)!==norm(candidate)&&norm(row.redirecttitle)!==norm(candidate))continue
   const r=await query({pageids:row.pageid,prop:'info|pageprops',inprop:'url',ppprop:'disambiguation'})
   if(r.pages?.length===1){const a=article(r.pages[0]);if(a)return a}
  }
 }
 return null
}
export function encodeWikipediaQR(url){
 const qr=qrcode(0,'L');qr.addData(url,'Byte');qr.make()
 return qr.createDataURL(8,32)
}
export function createWikiQR({image,compact,lookup=resolveWikipedia,encode=encodeWikipediaQR}){
 const cache=new Map();let active=null,serial=0,pending=false,retryAt=0
 function clear(){image.hidden=true;image.removeAttribute('src');image.removeAttribute('data-wikipedia-url')}
 async function update(){
  if(compact.matches||!active?.name){clear();return}
  const key=active.name.trim().toLocaleLowerCase('en')
  if(pending||Date.now()<retryAt)return
  const expected=serial;pending=true
  try{
   let found=cache.get(key)
   if(!cache.has(key)){found=await lookup(active.name);cache.set(key,found)}
   if(expected!==serial||compact.matches)return
   if(!found){clear();return}
   if(image.dataset.wikipediaUrl===found.url&&!image.hidden)return
   const src=encode(found.url)
   image.onload=()=>{if(expected===serial&&!compact.matches)image.hidden=false}
   image.onerror=()=>{if(expected===serial)clear()}
   image.dataset.wikipediaUrl=found.url;image.src=src
  }catch{if(expected===serial){clear();retryAt=Date.now()+30000}}
  finally{pending=false;if(expected!==serial)void update()}
 }
 function select(sha,name){
  if(active?.sha===sha&&active?.name===name){void update();return}
  active={sha,name};serial++;retryAt=0;clear();void update()
 }
 compact.addEventListener?.('change',()=>{serial++;retryAt=0;if(compact.matches)clear();else void update()})
 return {select,update}
}
