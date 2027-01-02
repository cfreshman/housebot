import {createServer} from 'node:http';
import {readFileSync,statSync} from 'node:fs';
import {resolve} from 'node:path';
import {DatabaseSync} from 'node:sqlite';
import {createHash,timingSafeEqual} from 'node:crypto';
import {guestHouseholdAuthority} from './guest-household-authority.mjs';
import {createRegisteredCameraCatalog} from './registered-camera-catalog.mjs';
import {GuestStore} from './guest-store.mjs';
import {guestFeedHandler} from './guest-feed.mjs';
import {guestHandler} from './guest-handler.mjs';
import {createRealBroker} from './real-broker.mjs';
import {createGuestOwnerPolicy} from './guest-owner-policy.mjs';
const root=new URL('.',import.meta.url), origin=process.env.GUEST_ORIGIN;
if(!origin||new URL(origin).protocol!=='https:'||new URL(origin).origin!==origin)throw Error('Set GUEST_ORIGIN to the paired HTTPS origin');
const env=process.env, port=Number(env.GUEST_PORT||3878);
const realCaps=env.GUEST_CAPABILITIES_FILE?JSON.parse(readFileSync(resolve(env.GUEST_CAPABILITIES_FILE),'utf8')):(await import('./real-read-capabilities.local.mjs')).realCaps;
const publicDir=env.GUEST_PUBLIC_DIR?resolve(env.GUEST_PUBLIC_DIR):null;
const state=env.GUEST_STATE, pairing=env.PAIR_DB, descriptor=env.PAIR_DESCRIPTOR;
if(!state||!pairing||!descriptor)throw Error('Guest fixture paths missing');
const catalog=createRegisteredCameraCatalog(realCaps);
const store=new GuestStore(resolve(state,'guests.sqlite'),{videoCallerReadCaps:realCaps,readCatalog:ownerId=>catalog.capabilities(ownerId),readPresentationTheme:ownerId=>catalog.theme(ownerId)});
const pairs=new DatabaseSync(pairing,{readOnly:true});
const {hash:desktopHash}=JSON.parse(readFileSync(descriptor,'utf8'));
const b64=/^[\w-]{43}$/;
const allowed=[
 {op:'map.live.read',resource:'demo-room',label:'Demo room map'},
 {op:'camera.live.read',resource:'demo-living',label:'Demo living camera'},
 {op:'camera.live.read',resource:'demo-kitchen',label:'Demo kitchen camera'},
 {op:'intercom.audio.request',resource:'demo-intercom',label:'Audio intercom (simulation)'},
 {op:'intercom.video.request',resource:'demo-intercom',label:'Video intercom (simulation)'},
 {op:'display.present',resource:'demo-kiosk',label:'Demo kiosk'},
 {op:'music.now-playing.read',resource:'demo-music',label:'Demo now playing'},
 {op:'music.playback',resource:'demo-music',label:'Demo playback controls'}
];
function transportOwner(){return pairs.prepare('SELECT code FROM peer WHERE id=1').get()?.code??null}
let homeBinding=null;const householdBindingPath=env.HOUSEBOT_GUEST_HOUSEHOLD_FILE||resolve(state,'guest-household-binding.json');try{const st=statSync(householdBindingPath);if(!st.isFile()||(st.mode&0o077)!==0)throw Error('Private household binding required');homeBinding=JSON.parse(readFileSync(householdBindingPath,'utf8'))}catch(e){if(e.code!=='ENOENT'||env.HOUSEBOT_GUEST_HOUSEHOLD_FILE)throw e}
const household=guestHouseholdAuthority({transportOwner,desktopHash,binding:homeBinding});
const owner=household.owner,resolveOwner=household.resolve;
function selectCapabilities(ownerId,homeId,requested){if(ownerId!==owner()||homeId!=='demo-home'||!Array.isArray(requested)||requested.length<1)throw Object.assign(Error('Invalid test-home capability selection'),{status:403});return requested.map(c=>{let selected=allowed.find(a=>a.op===c.op&&a.resource===c.resource);if(!selected)throw Object.assign(Error('Capability not available in test portal'),{status:403});return selected})}
function send(res,status,body,headers={}){res.writeHead(status,{'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY',...headers});res.end(body)}
async function collect(req,limit){let len=0,parts=[];if(Number(req.headers['content-length']||0)>limit)throw Object.assign(Error('Body too large'),{status:413});for await(const c of req){len+=c.length;if(len>limit)throw Object.assign(Error('Body too large'),{status:413});parts.push(c)}return Buffer.concat(parts,len)}
// Only installed real read controls are ready; no live intercom or write route is mounted here.
const ownerPolicy=createGuestOwnerPolicy({realReadCaps:()=>catalog.capabilities(owner())});
const handle=guestHandler({store,origin,resolveOwner,collect,send,resolveOwnerCapabilities:selectCapabilities,ownerPolicy});
const real=createRealBroker({store,resolveOwner,origin,collect,send,capabilities:realCaps,catalog});
const handleFeed=guestFeedHandler({store,canObserve:real.canObserve,origin,resolveOwner,collect,send});
const guestFiles=['index.html','guest.mjs','guest-media.mjs','orbit-controls-r180.mjs','guest.css','guest-feed-overlay.mjs'];
const staticFiles=new Map([['/housebot/guest/','housebot/guest/index.html'],...guestFiles.map(n=>['/housebot/guest/'+n,'housebot/guest/'+n])]);
if(publicDir)for(const n of ['housebot/guest/progressive-room-preview.mjs','housebot/housebot-sun-304.js','housebot/housebot-sun-299.css','icons.svg','noto-sans-mono.ttf','housebot/room-viewer.mjs','housebot/vendor/three.module.min.js','housebot/vendor/three.core.min.js','housebot/vendor/spark.module.min.js','housebot/vendor/Pass.js'])staticFiles.set('/'+n,n);
if(publicDir){const m=JSON.parse(readFileSync(resolve(publicDir,'guest-static.json'),'utf8'));const expected=new Set(staticFiles.values());if(m.kind!=='portable-guest-public-source'||m.receipts.length!==expected.size)throw Error('Run the portable guest source build');for(const x of m.receipts){if(!expected.delete(x.path))throw Error('Unexpected guest asset');const b=readFileSync(resolve(publicDir,x.path));if(b.length!==x.bytes||createHash('sha256').update(b).digest('hex')!==x.sha256)throw Error('Guest asset differs from build manifest')}if(expected.size)throw Error('Missing guest asset')}

const csp="default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; worker-src 'self' blob:; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'";
const mime={html:'text/html; charset=utf-8',mjs:'text/javascript; charset=utf-8',js:'text/javascript; charset=utf-8',css:'text/css; charset=utf-8',svg:'image/svg+xml',ttf:'font/ttf'};
const server=createServer(async(req,res)=>{try{const p=new URL(req.url,origin).pathname;if(await real.handle(req,res,p))return;if(await handleFeed(req,res,p))return;if(await handle(req,res,p))return;if(p==='/guest-health'){send(res,200,'{"ok":true,"fixture":true}',{'Content-Type':'application/json'});return}if(p==='/housebot/guest'){res.writeHead(308,{Location:'/housebot/guest/','Cache-Control':'no-store'});res.end();return}const n=staticFiles.get(p);if(!n||!['GET','HEAD'].includes(req.method)){send(res,404,'Not found');return}const bytes=readFileSync(publicDir?resolve(publicDir,n):new URL('public/'+n,root));send(res,200,req.method==='HEAD'?undefined:bytes,{'Content-Type':mime[n.split('.').at(-1)],'Content-Length':bytes.length,'Content-Security-Policy':csp,'Permissions-Policy':'camera=(), microphone=(), geolocation=(), payment=()'})}catch(e){if(!res.headersSent)send(res,400,'Invalid request');else res.destroy()}});
if(['issue-fixture','issue-real-test','issue-full-test'].includes(process.argv[2])){const o=owner();if(!o||!/^[-\w.:]{1,128}$/.test(o))throw Error('Owner unavailable');const isFixture=process.argv[2]==='issue-fixture',isFull=process.argv[2]==='issue-full-test',invite=store.issue(o,isFixture?'demo-home':isFull?'owner-test-full-home':'owner-test-home',isFixture?allowed:isFull?realCaps:realCaps.filter(c=>['home-room','living','kitchen'].includes(c.resource)));process.stdout.write(JSON.stringify({url:origin+'/housebot/guest/#invite='+invite.secret,expires:invite.expires,fixture:isFixture}));store.close();pairs.close()}else{server.listen(port,'127.0.0.1',()=>console.log('Housebot Guest fixture listening locally'));const shutdown=()=>{real.close();server.close(()=>{store.close();pairs.close();process.exit(0)})};process.on('SIGTERM',shutdown);process.on('SIGINT',shutdown)}

