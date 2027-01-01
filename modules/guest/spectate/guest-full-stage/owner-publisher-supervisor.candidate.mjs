// Staged owner-local process supervision. No guest input can select a binary or route.
// requestOwnerLease must use the existing authenticated owner RPC, not guest credentials.
import {createPublisherLease} from './registered-video-source.candidate.mjs';
export function createOwnerPublisherSupervisor({resolveSource,requestOwnerLease,launch,pairedDisplayLaunch=null,origin,clock=Date.now,monotonic=()=>performance.now(),pollMs=500,maxLeaseMs=5000,onDiagnostic=()=>{}}){
 if(![resolveSource,requestOwnerLease,launch].every(f=>typeof f==='function')||!/^wss:\/\/[^/?#@]+(?:\/[^?#@]*)?$/.test(origin)||pollMs<100||pollMs>1000||!Number.isSafeInteger(maxLeaseMs)||maxLeaseMs<1500||maxLeaseMs>5000)throw Error('invalid private publisher configuration');
 const lease=createPublisherLease({resolveSource,clock,ttlMs:maxLeaseMs});
 const children=new Map();
 const clean=v=>typeof v==='string'&&v.length>0&&!/[\r\n\0]/.test(v);
 const bindingSame=(a,b)=>a&&b&&['sourceId','op','layer','sourceEpoch','codec','width','height','rtspPort','path','transport'].every(k=>a[k]===b[k]);
 const report=(s,reason,extra={})=>{try{onDiagnostic({source:s.binding.sourceId,layer:s.binding.layer,reason,...extra})}catch{}};
 async function obtain(s){
  const b=s.binding,started=monotonic();let q;
  try{q=await requestOwnerLease({ownerId:s.ownerId,op:b.op,resource:b.sourceId,layer:b.layer,epoch:s.epoch,sourceEpoch:b.sourceEpoch})}catch(e){return {ok:false,terminal:e?.authorityDenied===true,reason:e?.authorityDenied===true?'authority-denied':'lease-transport-unavailable'}}
  const now=clock(),elapsed=monotonic()-started;
  // Explicit rejection or changed exact authority is terminal. A delayed
  // ordinary response does not renew but also cannot shorten an already
  // authenticated unexpired prior lease.
  if(q?.epochActive!==true||q.epoch!==s.epoch||q.op!==b.op||q.resource!==b.sourceId||q.layer!==b.layer||q.sourceEpoch!==b.sourceEpoch||!Array.isArray(q.capabilities))return {ok:false,terminal:true,reason:'authority-revoked'};
  if(!Number.isFinite(elapsed)||elapsed<0||!Number.isFinite(q.observedAt)||!Number.isFinite(q.expiresAt)||q.expiresAt<=q.observedAt||q.expiresAt-q.observedAt>maxLeaseMs)return {ok:false,terminal:true,reason:'invalid-lease'};
  if(elapsed>Math.min(3000,q.expiresAt-q.observedAt-100)||s.lastServerObservedAt!==undefined&&q.observedAt<=s.lastServerObservedAt)return {ok:false,terminal:false,reason:'lease-response-late',elapsedMs:Math.round(elapsed)};
  const caps=q.capabilities.filter(c=>Number.isFinite(c.expiresAt)&&c.expiresAt<=q.expiresAt&&c.expiresAt-q.observedAt>elapsed).map(c=>({...c,expiresAt:now-elapsed+(c.expiresAt-q.observedAt)}));
  const exactCaps=caps.filter(c=>c.ownerId===s.ownerId&&c.op===b.op&&c.resource===b.sourceId);
  if(!exactCaps.some(c=>c.grantId===s.grantId)||s.lastGrantIds?.some(id=>!exactCaps.some(c=>c.grantId===id)))return {ok:false,terminal:true,reason:'viewer-revoked'};
  // Missing a fresh local source metadata receipt is transient, but never
  // creates or extends a grant. A concrete changed binding is terminal.
  let current;try{current=await resolveSource({op:b.op,sourceId:b.sourceId,layer:b.layer})}catch{return {ok:false,terminal:false,reason:'source-receipt-unavailable'}}
  if(!current)return {ok:false,terminal:false,reason:'source-receipt-unavailable'};
  if(!bindingSame(b,current))return {ok:false,terminal:true,reason:'source-changed'};
  const ok=await lease.renew({ownerId:s.ownerId,epoch:s.epoch,binding:b,capabilities:caps});
  if(!ok)return {ok:false,terminal:true,reason:'local-lease-invalid'};

  const deadlineMono=started+Math.min(q.expiresAt-q.observedAt,...exactCaps.map(c=>c.expiresAt-(now-elapsed)));
  const ttlMs=Math.max(0,Math.floor(deadlineMono-monotonic()));
  if(ttlMs<=0)return {ok:false,terminal:false,reason:'lease-response-late',elapsedMs:Math.round(elapsed)};
  if(s.closed||deadlineMono<=monotonic())return {ok:false,terminal:true,reason:'deadline'};
  s.lastServerObservedAt=q.observedAt;s.lastGrantIds=[...new Set(exactCaps.map(c=>c.grantId))];s.deadlineMono=deadlineMono;
  return {ok:true,terminal:false,reason:'lease-renewed',elapsedMs:Math.round(elapsed)};
 }
 function terminate(s,reason){
  if(s.closed)return;s.closed=true;s.reason=reason;lease.stop(s.epoch);
  clearInterval(s.timer);clearInterval(s.pulseTimer);clearTimeout(s.guard);report(s,reason,{nativeStopCode:s.nativeStopCode??null});s.reject?.(Error('publisher unavailable'));
  try{s.child?.stop()}catch{}
  // A blocked native SDK or pipe may never respond. The launcher owns this exact child.
  if(s.child)s.killTimer=setTimeout(()=>{if(!s.exited)try{s.child.kill()}catch{}},250);
 }
 function pulse(s){
  if(s.closed)return;
  // Separate short native process watchdog from cloud round trip. It may
  // receive a local heartbeat ONLY while the exact prior server lease remains
  // within its charged monotonic deadline and local binding authority.
  if(monotonic()>=s.deadlineMono||!lease.allowed(s.epoch)){terminate(s,'deadline');return}
  try{s.seq++;if(s.child.renewLease){const remaining=Math.max(0,Math.floor(s.deadlineMono-monotonic()));s.child.renewLease(Math.min(s.binding.transport==='paired-browser-direct'?maxLeaseMs:1500,remaining),clock()+remaining)}else s.child.write('lease '+s.epoch+' '+s.seq+'\n')}catch{terminate(s,'publisher-pipe-unavailable')}
 }
 function arm(s){clearTimeout(s.guard);s.guard=setTimeout(()=>terminate(s,'deadline'),Math.max(0,s.deadlineMono-monotonic()))}
 async function renew(s){
  if(s.closed||s.busy)return;s.busy=true;
  try{const q=await obtain(s);if(s.closed)return;if(q.ok){arm(s);pulse(s);report(s,'lease-renewed',{elapsedMs:q.elapsedMs});return}
   if(q.terminal){terminate(s,q.reason);return}report(s,q.reason,{elapsedMs:q.elapsedMs??null});if(monotonic()>=s.deadlineMono||!lease.allowed(s.epoch))terminate(s,'deadline')
  }catch{if(monotonic()>=s.deadlineMono||!lease.allowed(s.epoch))terminate(s,'deadline');else report(s,'renewal-transport-unavailable')}finally{s.busy=false}
 }
 async function start({ownerId,grantId,epoch,binding,publisherToken,key,room,publisherIdentity}){
  if(![ownerId,grantId,epoch,publisherToken].every(clean)||children.has(epoch)||!binding||!['camera.live.read','kiosk.live.read'].includes(binding.op)||binding.layer!=='full'||!clean(binding.sourceEpoch)||binding.transport!=='paired-browser-direct'&&!clean(binding.path)||binding.transport==='paired-browser-direct'&&!pairedDisplayLaunch||!clean(binding.sourceId))throw Error('invalid owner binding');
  const secret=Buffer.from(key).toString('utf8');if(!/^[A-Za-z0-9_-]{43}$/.test(secret))throw Error('invalid owner key');
  const s={epoch,ownerId,grantId,binding,seq:1,closed:false,exited:false};children.set(epoch,s);
  try{
   const initial=await obtain(s);if(!initial.ok)throw Error('lease unavailable');
   const remaining=Math.max(0,Math.floor(s.deadlineMono-monotonic()));const child=s.child=binding.transport==='paired-browser-direct'?await pairedDisplayLaunch({binding,epoch,room,publisherIdentity,publisherToken,key,ttlMs:Math.min(maxLeaseMs,remaining),deadlineWall:clock()+remaining}):await launch({origin});if(monotonic()>=s.deadlineMono||!lease.allowed(epoch))throw Error('lease expired during launch');
   const ready=new Promise((resolve,reject)=>{s.reject=reject;
    child.onLine(line=>{
     if(s.closed)return;
     const m=/^PUBLISHED ([1-9][0-9]*) ([1-9][0-9]*) ([0-9]+) ([01])$/.exec(line);
     if(m){s.receipt={frames:Number(m[1]),bytes:Number(m[2]),sequence:Number(m[3]),keyframe:m[4]==='1'};if(monotonic()<s.deadlineMono&&lease.allowed(epoch))resolve(s);else terminate(s,'deadline')}
     else if(/^STOP_REASON (?:[1-9]|1[0-3])$/.test(line))s.nativeStopCode=Number(line.slice(12));
     else if(line==='STOPPED')terminate(s,'source-stopped');
    });
    child.onExit(()=>{s.exited=true;clearTimeout(s.killTimer);terminate(s,'source-exit')});
   });
   child.write([origin,publisherToken,secret,binding.sourceId,binding.sourceEpoch,binding.codec,binding.width,binding.height,binding.rtspPort,binding.path,epoch,1].join('\n')+'\n');
   arm(s);s.pulseTimer=setInterval(()=>pulse(s),250);
   s.timer=setInterval(()=>{void renew(s)},pollMs);
   return await ready;
  }catch{terminate(s,'start-failed');throw Error('publisher unavailable')}
 }
 async function stop(s){if(!s||children.get(s.epoch)!==s)return false;terminate(s,'owner-stop');return s.exited||await s.child?.waitForExit?.(1000)===true}
 return {start,stop,status:epoch=>{const s=children.get(epoch);if(s&&!s.closed&&(monotonic()>=s.deadlineMono||!lease.allowed(epoch)))terminate(s,'deadline');return s?{epoch,active:!s.closed,receipt:s.receipt,reason:s.reason}:null}};
}



