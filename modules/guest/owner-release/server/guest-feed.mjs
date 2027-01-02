import {randomUUID,createHash,timingSafeEqual} from 'node:crypto';
const HOUR24=86400000;
const deny=(m='Feed unavailable')=>{throw Object.assign(Error(m),{status:403})};
export function guestCanFeed(store,g,canObserve){
 if(!store.activeGrant(g)||store.readWindow(g)===null)return false;
 return typeof canObserve==="function"&&canObserve(g)===true;
}
export function createGuestFeed(store,canObserve){
 // Same guest database and stable household owner principal. No additional grant.
 store.d.exec("CREATE TABLE IF NOT EXISTS guest_feed(seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, owner TEXT NOT NULL, label TEXT NOT NULL, at INTEGER NOT NULL, challengeId TEXT NOT NULL UNIQUE, proofDigest TEXT NOT NULL); CREATE INDEX IF NOT EXISTS guest_feed_owner_at ON guest_feed(owner,at,seq)");
 function challenge(grantId){
  const g=store.getGrant(grantId);if(!guestCanFeed(store,g,canObserve))deny();
  return store.challenge(g.id,'guest-feed',{action:'feed'});
 }
 function execute(challengeId,signature){
  return store.tx(()=>{
   if(typeof signature!=='string')deny();const proofDigest=createHash('sha256').update(signature).digest('hex');
   const prior=store.d.prepare('SELECT id,at,owner,proofDigest FROM guest_feed WHERE challengeId=?').get(challengeId);
   if(prior){const c=store.d.prepare('SELECT subject,purpose FROM challenge WHERE id=?').get(challengeId),g=store.getGrant(c?.subject);if(c?.purpose!=='guest-feed'||!guestCanFeed(store,g,canObserve)||g.owner!==prior.owner||!timingSafeEqual(Buffer.from(proofDigest),Buffer.from(prior.proofDigest)))deny();return {fed:true,id:prior.id,at:prior.at}}
   const {c,payload}=store.take(challengeId,signature,'guest-feed'),g=store.getGrant(c.subject);
   if(payload.action!=='feed'||!guestCanFeed(store,g,canObserve))deny();
   // Private invite names and public link labels are assigned by the host.
   // Never use a public caller-provided name as the owner-defined label.
   const label=(g.publicCaller?g.publicLinkLabel:g.name)||'Guest',at=store.now(),id=randomUUID();
   store.d.prepare('INSERT INTO guest_feed(id,owner,label,at,challengeId,proofDigest) VALUES(?,?,?,?,?,?)').run(id,g.owner,label,at,c.id,proofDigest);
   return {fed:true,id,at};
  });
 }
 function list(owner,{after}={}){
  const at=store.now(),scope=createHash('sha256').update('guest-feed-owner-cursor-v1:'+owner).digest('hex');
  return store.tx(()=>{const cursor=store.d.prepare('SELECT id FROM guest_feed WHERE owner=? ORDER BY seq DESC LIMIT 1').get(owner)?.id??null;
   if(after===undefined)return {asOf:at,scope,cursor,events:store.d.prepare('SELECT id,label,at FROM guest_feed WHERE owner=? AND at>=? AND at<=? ORDER BY at,seq').all(owner,at-HOUR24,at)};
   const prior=after===null?{seq:0}:typeof after==='string'&&store.d.prepare('SELECT seq FROM guest_feed WHERE owner=? AND id=?').get(owner,after);if(!prior)deny('Feed cursor unavailable');
   return {asOf:at,scope,cursor,events:store.d.prepare('SELECT id,label,at FROM guest_feed WHERE owner=? AND seq>? AND at>=? AND at<=? ORDER BY seq').all(owner,prior.seq,at-HOUR24,at)};
  });
 }
 return {challenge,execute,list};
}
// Owned by the existing guest service; same origin check and owner resolver.
export function guestFeedHandler({store,canObserve,origin,originForRequest=()=>origin,resolveOwner,collect,send}){
 const feed=createGuestFeed(store,canObserve);
 return async(req,res,path)=>{
  const prefix='/v1/housebot-guest/',route=path.slice(prefix.length);
  if(!path.startsWith(prefix)||!['feed-challenge','feed','owner-feeds'].includes(route))return false;
  try{
   if(req.method!=='POST'||req.headers.origin!==originForRequest(req))deny('Origin or method refused');
   const m=JSON.parse((await collect(req,16384)).toString());let result;
   if(route==='owner-feeds'){
    const owner=await resolveOwner(req,m);if(!owner)deny('Owner required');
    if(Object.keys(m).some(k=>!['device','after'].includes(k)))deny('Invalid owner feed query');result=feed.list(owner,{after:m.after});
   }else if(route==='feed-challenge')result=feed.challenge(m.grantId);
   else result=feed.execute(m.challengeId,m.signature);
   send(res,200,JSON.stringify({ok:true,result}),{'Content-Type':'application/json','Cache-Control':'private, no-store','Referrer-Policy':'no-referrer'});
  }catch(e){send(res,e.status||400,JSON.stringify({ok:false,error:e.status?e.message:'Invalid request'}),{'Content-Type':'application/json','Cache-Control':'private, no-store','Referrer-Policy':'no-referrer'})}
  return true;
 };
}
