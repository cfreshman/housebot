// Mount before existing Guest handlers; server-side credentials never exposed.
import {readFileSync,statSync} from 'node:fs';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {IntercomRoomJournal} from './intercom-room-journal.candidate.mjs';
import {createRealIntercomBroker,intercomCaps} from './real-intercom-broker.durable-candidate.mjs';
export async function mountIntercom({store,state,credentialFile,staticRoot,LiveKit,resolveOwner,origin,collect,send,onIncoming,onState,resolveDisplay}){
 const assets=loadCallAssets(staticRoot);const sdk=LiveKit??await import("livekit-server-sdk");
 const f=statSync(credentialFile);if(!f.isFile()||(f.mode&0o077)!==0)throw Error('Private intercom credential file required');
 const c=JSON.parse(readFileSync(credentialFile,'utf8'));if(typeof c.key!=='string'||typeof c.secret!=='string'||c.secret.length<32)throw Error('Invalid local issuer configuration');
 const RoomService=new sdk.RoomServiceClient('http://127.0.0.1:7880',c.key,c.secret);
 const roomJournal=new IntercomRoomJournal(join(state,'intercom-room-journal.sqlite'));
 const recovery=await roomJournal.recover(RoomService);if(!recovery.confirmed){roomJournal.close();throw Error('Prior intercom rooms could not be closed')}
 const broker=createRealIntercomBroker({store,resolveOwner,origin,collect,send,onIncoming,onState,resolveDisplay,issuer:{AccessToken:sdk.AccessToken,TrackSource:sdk.TrackSource,RoomService,apiKey:c.key,apiSecret:c.secret,url:origin.replace(/^http/,'ws'),roomJournal}});
 const callPage=createCallPageHandler({broker,origin,send,assets});
 return {handle:callPage,capabilities:intercomCaps,readyCapabilities:owner=>broker.readyCapabilities(owner),recoveredRooms:recovery.rooms,async close(){try{return await broker.close()}finally{roomJournal.close()}}};
}
export function loadCallAssets(staticRoot){
 const list={"livekit-client.umd.js":"text/javascript; charset=utf-8","LIVEKIT-LICENSE.txt":"text/plain; charset=utf-8","call-page.mjs":"text/javascript; charset=utf-8","intercom-guest-console.candidate.mjs":"text/javascript; charset=utf-8","intercom-browser.candidate.mjs":"text/javascript; charset=utf-8","intercom-cues.mjs":"text/javascript; charset=utf-8"};const out=new Map();for(const [name,type]of Object.entries(list)){const bytes=readFileSync(join(staticRoot,name));if(name==="livekit-client.umd.js"&&createHash("sha256").update(bytes).digest("hex")!=="d82d9d2075fd0b0dfb28d3f00f2e6149932f2f04289f00c29f0bbb18cc246eac")throw Error("SDK artifact integrity");out.set("/housebot/guest/intercom/"+name,{type,bytes})}return out;
}
export function createCallPageHandler({broker,origin,send,assets=new Map()}){return async(req,res,path)=>{
  const asset=assets.get(path);if(asset&&["GET","HEAD"].includes(req.method)){send(res,200,req.method==="HEAD"?undefined:asset.bytes,{"Content-Type":asset.type,"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","Permissions-Policy":"microphone=(), camera=(), geolocation=(), payment=()"});return true;}
  if(path!=='/housebot/guest/call/')return broker.handle(req,res,path);
  const a=broker.authorizePage(req);
  const headers={'Content-Type':'text/html; charset=utf-8','Cache-Control':'private, no-store','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','Permissions-Policy':a?'microphone=(self), camera='+(a.camera?'(self)':'()')+', geolocation=(), payment=()':'microphone=(), camera=(), geolocation=(), payment=()','Content-Security-Policy':"default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; script-src 'self'; connect-src 'self' "+new URL(origin).origin.replace(/^http/,'ws')+"; media-src 'self' blob:; img-src 'self' data: blob:; style-src 'self'",'Set-Cookie':'__Host-hb-call-page=; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age=0'};
  if(!a){send(res,403,'Call page unavailable; return to your Guest portal.',headers);return true}
  if(!/^[a-f0-9-]{36}$/.test(a.callId))throw Error('Invalid call identity');
  send(res,200,'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Housebot Intercom</title><link rel="stylesheet" href="/housebot/guest/guest.css"><script src="/housebot/guest/intercom/livekit-client.umd.js"></script><script type="module" src="/housebot/guest/intercom/call-page.mjs"></script></head><body><main id="call" data-call-id="'+a.callId+'" data-kind="'+a.kind+'"><h1>Intercom</h1><p>Resident accepted. Join when ready.</p></main></body></html>',headers);return true
 };

}
