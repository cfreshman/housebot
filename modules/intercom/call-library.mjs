// Owner-private audio library. This source is dormant until the existing
// paired publisher explicitly mounts it with an authorized guest policy.
import { DatabaseSync } from 'node:sqlite';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

const RATE=16000, SIDES=['room','guest'], FRAME_LIMIT=RATE*2, MAX_PAGE=RATE*30;
const validId=x=>typeof x==='string'&&x.length>0&&x.length<=200;
const validTime=x=>Number.isSafeInteger(x)&&x>=0;
const sample=(b,i)=>b.readInt16LE(i*2);
export function wav(pcm){
 const b=Buffer.alloc(44+pcm.length);
 b.write('RIFF');b.writeUInt32LE(b.length-8,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(RATE,24);b.writeUInt32LE(RATE*2,28);b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(pcm.length,40);pcm.copy(b,44);return b;
}
export function createCallLibrary({instanceRoot,ownerId,clock=Date.now}){
 if(!validId(ownerId)||!instanceRoot)throw Error('Owner-local library required');
 const dir=join(instanceRoot,'intercom-calls');mkdirSync(dir,{recursive:true,mode:0o700});
 const db=new DatabaseSync(join(dir,'audio.sqlite'));db.exec(`
 PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=2000;
 CREATE TABLE IF NOT EXISTS calls(owner TEXT NOT NULL,id TEXT NOT NULL,session TEXT NOT NULL,epoch INTEGER NOT NULL,caller TEXT NOT NULL,kind TEXT NOT NULL,requested INTEGER,accepted INTEGER,connected INTEGER,ended INTEGER,recording INTEGER NOT NULL,reason TEXT,PRIMARY KEY(owner,id));
 CREATE TABLE IF NOT EXISTS chunks(owner TEXT NOT NULL,call TEXT NOT NULL,side TEXT NOT NULL,start INTEGER NOT NULL,n INTEGER NOT NULL,pcm BLOB NOT NULL,PRIMARY KEY(owner,call,side,start));
 CREATE TABLE IF NOT EXISTS call_intervals(owner TEXT NOT NULL,call TEXT NOT NULL,start INTEGER NOT NULL,stop INTEGER,PRIMARY KEY(owner,call,start));
 CREATE INDEX IF NOT EXISTS chunk_ranges ON chunks(owner,call,side,start);
 `);
 // A restart cannot silently resume recording without a new exact connected
 // authority observation. Existing partial records are recoverable, not extended.
 db.prepare("UPDATE calls SET ended=MAX(COALESCE(connected,accepted,requested),COALESCE(connected,accepted,requested)+COALESCE((SELECT CAST((MAX(start+n)*1000+15999)/16000 AS INTEGER) FROM chunks WHERE chunks.owner=calls.owner AND chunks.call=calls.id),0)),reason='interrupted' WHERE owner=? AND ended IS NULL").run(ownerId);
 db.prepare('UPDATE call_intervals SET stop=MAX(start,COALESCE((SELECT ended FROM calls WHERE calls.owner=call_intervals.owner AND calls.id=call_intervals.call),start)) WHERE owner=? AND stop IS NULL').run(ownerId);
 const current=new Map();
 const find=id=>db.prepare('SELECT * FROM calls WHERE owner=? AND id=?').get(ownerId,id);
 function begin(r){
  if(!r||!validId(r.id)||!validId(r.sessionId)||!Number.isSafeInteger(r.epoch)||r.state!=='accepted'||!validTime(r.connectedAt)||!validTime(r.acceptedAt)||r.connectedAt<r.acceptedAt)return false;
  if(find(r.id))return false;
  const rec=r.recordingAudio===true&&r.recordingDisclosure===true;
  db.prepare('INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,?,?,?,?)').run(ownerId,r.id,r.sessionId,r.epoch,String(r.callerName||'Guest').slice(0,96),r.kind==='video'?'video':'audio',validTime(r.requestedAt)?r.requestedAt:null,r.acceptedAt,r.connectedAt,null,rec?1:0,null);
  db.prepare('INSERT INTO call_intervals VALUES(?,?,?,NULL)').run(ownerId,r.id,r.connectedAt);
  current.set(r.id,{session:r.sessionId,epoch:r.epoch,connectedAt:r.connectedAt,connected:true,recording:rec,ends:{room:0,guest:0},lastAt:r.connectedAt});return true;
 }
 function append(a,side,{at,startSample,pcm}){
  const r=current.get(a?.callId);if(!r||!r.recording||!r.connected||r.session!==a.sessionId||r.epoch!==a.epoch||!SIDES.includes(side)||!(pcm instanceof Uint8Array)||pcm.byteLength%2||!pcm.byteLength||pcm.byteLength>FRAME_LIMIT*2)return false;
  const pos=startSample===undefined?(validTime(at)?Math.round((at-r.connectedAt)*RATE/1000):-1):startSample;if(!validTime(pos)||pos>Math.floor((clock()+2000-r.connectedAt)*RATE/1000))return false;
  const input=Buffer.from(pcm);const overlap=Math.max(0,r.ends[side]-pos);if(overlap>=input.length/2)return false;
  const start=pos+overlap,b=input.subarray(overlap*2),n=b.length/2;
  db.prepare('INSERT OR IGNORE INTO chunks VALUES(?,?,?,?,?,?)').run(ownerId,a.callId,side,start,n,b);
  r.ends[side]=start+n;r.lastAt=Math.max(r.lastAt,r.connectedAt+Math.ceil((start+n)*1000/RATE));return true;
 }
 function state(a,connected,at=clock()){
  const r=current.get(a?.callId);if(!r||r.session!==a.sessionId||r.epoch!==a.epoch||r.connected===connected||!validTime(at))return false;
  if(connected)db.prepare('INSERT OR IGNORE INTO call_intervals VALUES(?,?,?,NULL)').run(ownerId,a.callId,Math.max(r.connectedAt,at));
  else db.prepare('UPDATE call_intervals SET stop=MAX(start,?) WHERE owner=? AND call=? AND stop IS NULL').run(at,ownerId,a.callId);
  r.connected=connected;return true;
 }
 function rebind(a,epoch,at=clock()){
  const r=current.get(a?.callId);if(!r||r.session!==a.sessionId||r.epoch!==a.epoch||!Number.isSafeInteger(epoch)||epoch<=r.epoch||!validTime(at))return false;
  state(a,false,at);db.prepare('UPDATE calls SET epoch=? WHERE owner=? AND id=? AND ended IS NULL').run(epoch,ownerId,a.callId);r.epoch=epoch;return true;
 }
 function finish(a,reason='ended',at=clock()){
  const r=current.get(a?.callId);if(!r||r.session!==a.sessionId||r.epoch!==a.epoch)return false;
  state(a,false,Math.max(r.connectedAt,validTime(at)?at:r.lastAt));current.delete(a.callId);db.prepare('UPDATE calls SET ended=?,reason=? WHERE owner=? AND id=? AND ended IS NULL').run(Math.max(r.connectedAt,validTime(at)?at:r.lastAt),String(reason).slice(0,80),ownerId,a.callId);return true;
 }
 const rowsForSession=id=>db.prepare('SELECT id,caller,kind,requested,accepted,connected,ended,recording,reason FROM calls WHERE owner=? AND session=? ORDER BY connected,id').all(ownerId,id);
 function summarize(r){
  const parts=db.prepare('SELECT side,SUM(n) AS samples FROM chunks WHERE owner=? AND call=? GROUP BY side').all(ownerId,r.id);
  const connectionMs=db.prepare('SELECT COALESCE(SUM(MAX(0,stop-start)),0) AS ms FROM call_intervals WHERE owner=? AND call=?').get(ownerId,r.id).ms;
  return {...r,recording:r.recording===1,durationMs:Math.max(0,r.ended-r.connected),connectionMs,sides:parts.map(p=>({side:p.side,samples:p.samples}))};
 }
 function groupSummary(session,rows){
  const connected=Math.min(...rows.map(r=>r.connected)),ended=Math.max(...rows.map(r=>r.ended)),members=rows.map(summarize);
  const intervals=db.prepare('SELECT i.start,i.stop FROM call_intervals i JOIN calls c ON c.owner=i.owner AND c.id=i.call WHERE c.owner=? AND c.session=? AND i.stop IS NOT NULL ORDER BY i.start').all(ownerId,session);let last=0,connectionMs=0;
  for(const i of intervals){connectionMs+=Math.max(0,i.stop-Math.max(i.start,last));last=Math.max(last,i.stop)}
  const room=members.reduce((n,r)=>n+(r.recording?(r.sides.find(x=>x.side==='room')?.samples??0):0),0);
  const sides=[...(room?[{side:'room',samples:room,label:'Room'}]:[]),...members.flatMap(r=>{const p=r.recording&&r.sides.find(x=>x.side==='guest');return p?[{side:'guest:'+r.id,samples:p.samples,label:r.caller}]:[]})];
  const recording=members.some(r=>r.recording),recordingScope=recording?(members.every(r=>r.recording)?'all-participants':'partial-participants'):'not-recorded';
  return {id:'session:'+session,group:true,caller:'Group call',kind:rows.some(r=>r.kind==='video')?'video':'audio',connected,ended,durationMs:ended-connected,connectionMs,recording,recordingScope,sides,participants:members.map(r=>({id:r.id,name:r.caller,recording:r.recording,connected:r.connected,ended:r.ended}))};
 }
 function list({before=Number.MAX_SAFE_INTEGER,limit=40}={}){
  if(!validTime(before)||!Number.isSafeInteger(limit)||limit<1||limit>100)throw Error('Invalid page');
  const sessions=db.prepare('SELECT session,MIN(connected) AS first FROM calls WHERE owner=? GROUP BY session HAVING SUM(ended IS NULL)=0 AND MIN(connected)<? ORDER BY first DESC LIMIT ?').all(ownerId,before,limit);
  return sessions.map(x=>{const rows=rowsForSession(x.session);return rows.length===1?summarize(rows[0]):groupSummary(x.session,rows)});
 }
 function groupAudio({id,side='mix',offsetMs=0,durationMs=30000}){
  const session=id.slice('session:'.length),rows=rowsForSession(session);if(rows.length<2||rows.some(r=>r.ended===null)||!rows.some(r=>r.recording===1)||!validTime(offsetMs)||!Number.isSafeInteger(durationMs)||durationMs<1||durationMs>30000)throw Error('Recording unavailable');
  const g=groupSummary(session,rows),keys=['room',...rows.filter(r=>r.recording===1).map(r=>'guest:'+r.id)];
  if(side!=='mix'&&!keys.includes(side))throw Error('Recording track unavailable');
  const start=Math.round(offsetMs*RATE/1000),total=Math.ceil(g.durationMs*RATE/1000),end=Math.min(total,start+Math.round(durationMs*RATE/1000),start+MAX_PAGE),n=end-start;if(n<=0)throw Error('Audio range unavailable');
  const coverage={},tracks={};const wanted=side==='mix'?keys:[side];
  const q=db.prepare('SELECT start,n,pcm FROM chunks WHERE owner=? AND call=? AND side=? AND start<? AND start+n>? ORDER BY start');
  for(const key of wanted){
   const out=Buffer.alloc(n*2),ranges=[];
   for(const r of rows){if(!r.recording||key!=='room'&&key!=='guest:'+r.id)continue;const shift=Math.round((r.connected-g.connected)*RATE/1000),nativeSide=key==='room'?'room':'guest';
    for(const c of q.all(ownerId,r.id,nativeSide,end-shift,start-shift)){
     const a=Math.max(start,c.start+shift),z=Math.min(end,c.start+c.n+shift);if(z<=a)continue;
     // Room is a single digital stem even if its storage owner changes; copy
     // overlaps instead of adding them twice. Guest tracks are distinct.
     Buffer.from(c.pcm).copy(out,(a-start)*2,(a-shift-c.start)*2,(z-shift-c.start)*2);ranges.push({start:a-start,end:z-start});
    }
   }
   ranges.sort((a,b)=>a.start-b.start);const spans=[];for(const i of ranges){const last=spans.at(-1);if(last&&last.end>=i.start)last.end=Math.max(last.end,i.end);else spans.push({...i})}
   let at=0;const gaps=[];for(const i of spans){if(i.start>at)gaps.push([at,i.start]);at=i.end}if(at<n)gaps.push([at,n]);coverage[key]={capturedSamples:spans.reduce((sum,x)=>sum+x.end-x.start,0),gapsMs:gaps.map(([a,b])=>[offsetMs+a*1000/RATE,offsetMs+b*1000/RATE])};tracks[key]=out;
  }
  let bytes;if(side==='mix'){const mix=Buffer.alloc(n*2),sources=Object.values(tracks);for(let i=0;i<n;i++){const v=sources.reduce((sum,b)=>sum+sample(b,i),0);mix.writeInt16LE(Math.max(-32768,Math.min(32767,v)),i*2)}bytes=wav(mix)}else bytes=wav(tracks[side]);
  return {kind:'call-audio-wav',offsetMs,durationMs:n*1000/RATE,totalMs:total*1000/RATE,coverage,recordingScope:g.recordingScope,bytes:new Uint8Array(bytes)};
 }
 function audio({id,side='mix',offsetMs=0,durationMs=30000}){
  if(typeof id==='string'&&id.startsWith('session:'))return groupAudio({id,side,offsetMs,durationMs});
  const r=find(id);if(!r||r.ended===null||!r.recording||!['mix',...SIDES].includes(side)||!validTime(offsetMs)||!Number.isSafeInteger(durationMs)||durationMs<1||durationMs>30000)throw Error('Recording unavailable');
  const start=Math.round(offsetMs*RATE/1000),total=Math.ceil((r.ended-r.connected)*RATE/1000),end=Math.min(total,start+Math.round(durationMs*RATE/1000),start+MAX_PAGE),n=end-start;
  if(n<=0)throw Error('Audio range unavailable');
  const tracks={},coverage={};for(const s of SIDES){tracks[s]=Buffer.alloc(n*2);const intervals=[];
   const rows=db.prepare('SELECT start,n,pcm FROM chunks WHERE owner=? AND call=? AND side=? AND start<? AND start+n>? ORDER BY start').all(ownerId,id,s,end,start);
   for(const c of rows){const a=Math.max(start,c.start),z=Math.min(end,c.start+c.n);Buffer.from(c.pcm).copy(tracks[s],(a-start)*2,(a-c.start)*2,(z-c.start)*2);const prev=intervals.at(-1);if(prev&&prev.end>=a-start)prev.end=Math.max(prev.end,z-start);else intervals.push({start:a-start,end:z-start})}
   const gaps=[];let at=0;for(const i of intervals){if(i.start>at)gaps.push([at,i.start]);at=i.end}if(at<n)gaps.push([at,n]);coverage[s]={capturedSamples:intervals.reduce((sum,x)=>sum+x.end-x.start,0),gapsMs:gaps.map(([a,b])=>[offsetMs+a*1000/RATE,offsetMs+b*1000/RATE])};
  }
  let bytes;if(side==='mix'){const m=Buffer.alloc(n*2);for(let i=0;i<n;i++)m.writeInt16LE(Math.max(-32768,Math.min(32767,sample(tracks.room,i)+sample(tracks.guest,i))),i*2);bytes=wav(m)}else bytes=wav(tracks[side]);
  return {kind:'call-audio-wav',offsetMs,durationMs:n*1000/RATE,totalMs:total*1000/RATE,coverage,bytes:new Uint8Array(bytes)};
 }
 return {begin,append,state,rebind,finish,list,audio,close(){for(const [callId,r] of current)finish({callId,sessionId:r.session,epoch:r.epoch},'interrupted');db.close()}};
}




