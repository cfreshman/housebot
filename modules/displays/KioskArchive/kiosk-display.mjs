import {DatabaseSync} from 'node:sqlite'
import {actionResult} from '../control/action-result.mjs'
import {createHash} from 'node:crypto'
import {readFileSync,mkdirSync} from 'node:fs'
import {dirname,extname,resolve} from 'node:path'
import {setTimeout as delay} from 'node:timers/promises'
export const defaultRoot=process.env.KIOSK_DISPLAY_DB||'D:/turtle-hares/kiosk-display.sqlite'
const mimeByExt={'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.gif':'image/gif','.svg':'image/svg+xml','.html':'text/html','.htm':'text/html','.mp4':'video/mp4','.webm':'video/webm'}
export function normalizeDisplay(input){
 const {id,title,url,html,svg,filePath,durationSeconds,action}=input
 const kind=input.kind==='svg'?'image':input.kind
 if(input.kind==='svg'&&(typeof svg!=='string'||!svg.trim()||filePath||url||html))throw Error('For kind svg, supply only the complete standalone SVG in svg.')
 if(typeof id!=='string'||!id||!['image','html','url','video','clear','browser'].includes(kind))throw Error('Invalid display request.')
 const durationMs=durationSeconds===null?null:durationSeconds===undefined?900000:durationSeconds*1000
 if(durationMs!==null&&(!Number.isSafeInteger(durationMs)||durationMs<=0))throw Error('Duration must be positive seconds or null (forever).')
 const r={id,kind,title:typeof title==='string'?title:'',durationMs}
 if(kind==='clear')return r
 if(kind==='browser'){if(!['back','forward','reload'].includes(action)||filePath||url||html||svg)throw Error('Choose a browser action: back, forward, or reload.');r.action=action;return r}
 if(kind==='url'){const u=new URL(url);if(!['http:','https:'].includes(u.protocol)||u.username||u.password)throw Error('Use an HTTP(S) website.');r.url=u.href;return r}
 let data,mime
 if(filePath){data=readFileSync(resolve(filePath));mime=mimeByExt[extname(filePath).toLowerCase()]}
 else if(kind==='html'&&typeof html==='string'){data=Buffer.from(html);mime='text/html'}
 else if(kind==='image'&&typeof svg==='string'){data=Buffer.from(svg);mime='image/svg+xml'}
 if(!data?.length||!mime||!(kind==='html'?mime==='text/html':mime.startsWith(kind+'/')))throw Error('Provide a matching image/video/HTML file, original SVG, or original HTML.')
 r.mime=mime;r.data=data.toString('base64');r.sha256=createHash('sha256').update(data).digest('hex');return r
}
export function openDisplay(root=defaultRoot){
 mkdirSync(dirname(root),{recursive:true});const db=new DatabaseSync(root);db.exec("PRAGMA journal_mode=WAL; PRAGMA busy_timeout=3000; CREATE TABLE IF NOT EXISTS displays(id TEXT PRIMARY KEY, request TEXT NOT NULL, created INTEGER NOT NULL, phase TEXT NOT NULL, started INTEGER); CREATE TABLE IF NOT EXISTS display_current(slot INTEGER PRIMARY KEY CHECK(slot=1),id TEXT NOT NULL)")
 if(!db.prepare('PRAGMA table_info(displays)').all().some(c=>c.name==='browser')){try{db.exec('ALTER TABLE displays ADD COLUMN browser TEXT')}catch(e){if(!db.prepare('PRAGMA table_info(displays)').all().some(c=>c.name==='browser'))throw e}}
 const row=id=>db.prepare('SELECT * FROM displays WHERE id=?').get(id)
 const current=()=>db.prepare('SELECT d.* FROM display_current c JOIN displays d ON d.id=c.id WHERE c.slot=1').get()
 const brief=r=>r&&({id:r.id,phase:r.phase,startedAt:r.started,requestedAt:r.created,...(r.browser?{browser:JSON.parse(r.browser)}:{})})
 function publish(r){
  const body=JSON.stringify(r);db.exec('BEGIN IMMEDIATE')
  try{const prior=row(r.id);if(prior&&prior.request!==body)throw Error('Request ID already belongs to different content.')
   if(!prior){db.prepare("INSERT INTO displays(id,request,created,phase,started) VALUES(?,?,?,'pending',NULL)").run(r.id,body,Date.now());db.prepare("INSERT INTO display_current VALUES(1,?) ON CONFLICT(slot) DO UPDATE SET id=excluded.id").run(r.id)}
   db.exec('COMMIT');return brief(row(r.id))
  }catch(e){db.exec('ROLLBACK');throw e}
 }
 function pull(receipt){
  const r=current();if(!r)return {request:null}
  if(receipt?.id!==r.id)return {request:JSON.parse(r.request)}
  if(['pending','displayed','loaded','failed','expired','cleared'].includes(receipt.phase)){
   const phase=receipt.phase,started=Number.isSafeInteger(receipt.startedAt)?receipt.startedAt:null
   const b=receipt.browser,browser=b?.mode==='chrome'&&['top-level-navigation-complete','top-level-address-observed','automation-permission-required','browser-command-complete','no-browser-session','submission-unconfirmed','navigation-unconfirmed','browser-tab-closed','browser-operation-unconfirmed','expired','kiosk-return-unconfirmed'].includes(b.state)?JSON.stringify({mode:'chrome',state:b.state,...(b.media&&['ok','unavailable'].includes(b.media.inspection)&&['unknown','unavailable','ended','scheduled','live-indicated'].includes(b.media.availability)&&['unknown','no-media','paused','buffering','playing-indicated','ended','error'].includes(b.media.playback)&&Number.isSafeInteger(b.media.observedAt)?{media:{inspection:b.media.inspection,availability:b.media.availability,playback:b.media.playback,observedAt:b.media.observedAt,...(Number.isSafeInteger(b.media.mediaCount)&&b.media.mediaCount>=0&&b.media.mediaCount<=16?{mediaCount:b.media.mediaCount}:{})}}:{})}):null
   db.prepare('UPDATE displays SET phase=?,started=coalesce(started,?),browser=coalesce(?,browser) WHERE id=?').run(phase,started,browser,r.id)
  }
  return {request:null}
 }
 return {publish,pull,status:id=>brief(id?row(id):current()),close:()=>db.close()}
}
export async function showOnTV(input,{active=()=>true,signal,root=defaultRoot,waitMs=12000}={}){
 if(!active())throw Error('Display request is no longer authorized.')
 const r=normalizeDisplay(input),store=openDisplay(root)
 try{let s=store.publish(r);const end=Date.now()+waitMs;while(s.phase==='pending'&&active()&&!signal?.aborted&&Date.now()<end){await delay(500,undefined,{signal});s=store.status(r.id)}
 const browserState=s.browser?.state;
 const unconfirmed=typeof browserState==='string'&&browserState.includes('unconfirmed');
 const phase=s.phase==='pending'?'requested':s.phase==='displayed'&&browserState==='top-level-address-observed'?'executing':s.phase==='expired'||unconfirmed?'unknown':s.phase==='failed'?'failed':'completed';
 const actionReceipt=actionResult({actionId:r.id,capability:'show_on_tv',operation:r.kind==='browser'?r.action:r.kind,target:{display:'paired-kiosk'},phase,requestedAtMs:s.requestedAt,evidenceKind:phase==='requested'?'none':'endpoint-report',evidenceRefs:[r.id],matched:phase==='completed'?true:null});
 return {...s,actionReceipt,...(s.browser?.media?.inspection==='ok'?{mediaNote:s.browser.media.availability==='unavailable'?'The page reports its media is unavailable.':s.browser.media.availability==='ended'?'The page reports its stream ended.':s.browser.media.availability==='scheduled'?'The page indicates a scheduled stream, not verified live.':s.browser.media.availability==='live-indicated'?'The page indicates live media; actual playback is not independently verified.':'No definitive page availability indicator.'}:s.browser?.media?.inspection==='unavailable'?{mediaNote:'Chrome media status inspection unavailable; playback cannot be verified.'}:{}),note:s.phase==='displayed'?(s.browser?.state==='top-level-address-observed'?'Dedicated Chrome tab shows the requested web address while loading. Page content and playback are not verified.':'Kiosk acknowledged rendering.'):s.phase==='loaded'?(s.browser?.state==='top-level-navigation-complete'?'Chrome top-level active tab reported navigation complete; playback and site access unverified.':s.browser?.state==='browser-command-complete'?'Chrome reported the owned tab ready after the command; history boundaries may leave the address unchanged.':'Kiosk loaded the website frame; site embedding restrictions can prevent visual content.'):s.phase==='pending'?'Request sent; not yet confirmed displayed.':s.browser?.state==='automation-permission-required'?'macOS denied Chrome/Safari automation permission. The owner can grant permission if desired.':s.phase}
 }finally{store.close()}
}
export async function handleDisplayRoute(req,reply){
 if(req.url!=='/kiosk_display/pull'||req.method!=='POST')return false
 try{const n=Number(req.headers['content-length']);if(!Number.isSafeInteger(n)||n<1||n>4096)throw Error();let count=0;const chunks=[];for await(const c of req){count+=c.length;if(count>n)throw Error();chunks.push(c)}if(count!==n)throw Error()
 const receipt=JSON.parse(Buffer.concat(chunks));const s=openDisplay();try{reply(200,s.pull(receipt))}finally{s.close()}
 }catch{reply(422,{error:'Invalid display receipt'})}return true
}
