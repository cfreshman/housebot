import {readFile,writeFile,stat,rename,unlink} from 'node:fs/promises'
import {join,dirname,basename,extname} from 'node:path'
import {createReadStream} from 'node:fs'
import {createHash,randomUUID} from 'node:crypto'
import {execFile} from 'node:child_process'
import {promisify} from 'node:util'
const run=promisify(execFile), finite=Number.isFinite
const hash=async p=>{const h=createHash('sha256');for await(const b of createReadStream(p))h.update(b);return h.digest('hex')}
const fail=reason=>({usable:false,reason})
const eps=1e-6
function fpsFrame(f){const start=Number(f.best_effort_timestamp_time),duration=Number(f.duration_time??f.pkt_duration_time);return {start,end:start+duration,duration}}
async function probe(bin,path,signal){
 const {stdout}=await run(bin,['-v','error','-show_streams','-show_frames','-show_entries','stream=index,codec_type,codec_name,time_base,start_time,duration:frame=media_type,best_effort_timestamp_time,duration_time,pkt_duration_time','-of','json',path],{windowsHide:true,maxBuffer:64*1024*1024,signal})
 const o=JSON.parse(stdout), typed=k=>o.frames.filter(f=>f.media_type===k).map(fpsFrame);
 const video=typed('video'),vs=o.streams.find(s=>s.codec_type==='video')
 // Adjacent native decoded presentation timestamps bound held video frames;
 // browser MediaRecorder may omit packet duration or report one mux tick.
 const verifiedEnd=Number(vs?.start_time)+Number(vs?.duration)
 for(let i=0;i<video.length;i++){
  const f=video[i],next=video[i+1]?.start
  const end=Number.isFinite(next)&&next>f.start?next:Number.isFinite(verifiedEnd)&&verifiedEnd>f.start?verifiedEnd:f.end
  if(Number.isFinite(end)&&end>f.start){f.end=end;f.duration=end-f.start}
 }
 // A terminal frame without either a native duration or stream-end bound
 // cannot contribute a verified interval.
 if(video.length&&!Number.isFinite(video.at(-1).end))video.pop()
 return {video,audio:typed('audio'),streams:o.streams}
}
function interval(frames){if(!frames.length||frames.some(f=>!finite(f.start)||!finite(f.end)||!(f.duration>0)))throw Error('Unverified native frame time');return {start:Math.min(...frames.map(f=>f.start)),end:Math.max(...frames.map(f=>f.end))}}
export async function validatePartialCapture({dir,session,partialWindow,signal}){
 let scratch,success=false;const made=[];const active=()=>signal?.throwIfAborted();
 try{active();
  if(partialWindow?.basis!=='performance-monotonic'||!finite(partialWindow.startMono)||!finite(partialWindow.lastVideoMono)||partialWindow.lastVideoMono<=partialWindow.startMono)return fail('No verified video callback interval')
  if(!['video.mp4','video.webm'].includes(session.video))return fail('Unsupported source container')
  const video=join(dir,session.video),timeline=join(dir,session.timeline??'timeline.jsonl'),raw=await readFile(timeline,'utf8'),rows=raw.trim().split('\n').map(JSON.parse),videoBytes=(await stat(video)).size
  if(videoBytes!==session.bytes||rows.length!==session.next)return fail('Incomplete committed input')
  let offset=0;const events=[],rawFile=await import('node:fs/promises').then(m=>m.open(video,'r'));
  try{for(let i=0;i<rows.length;i++){active();const q=rows[i],r=q.record;if(r?.id!==session.id||r.seq!==i||q.offset!==offset||!Number.isSafeInteger(q.length)||q.length<0||!Array.isArray(r.events))return fail('Invalid committed timeline');const b=Buffer.alloc(q.length);if((await rawFile.read(b,0,b.length,offset)).bytesRead!==b.length||createHash('sha256').update(b).digest('hex')!==q.sha256)return fail('Committed media mismatch');offset+=b.length;events.push(...r.events)}}finally{await rawFile.close()}
  if(offset!==videoBytes)return fail('Unaccounted input bytes')
  const begin=events.find(e=>e[0]==='recording-start'&&e[2]?.startMono===partialWindow.startMono)
  const witnessed=events.some(e=>e[0]==='preview'&&Array.isArray(e[2])&&finite(e[2][0])&&Math.abs(e[2][0]-partialWindow.lastVideoMono)<=eps)
  if(!begin||!witnessed)return fail('Missing exact recording-start or last-video witness')
  const ffmpeg=process.env.HOUSEBOT_FFMPEG||'ffmpeg',ffprobe=process.env.HOUSEBOT_FFPROBE||(dirname(ffmpeg)==='.'?'ffprobe':join(dirname(ffmpeg),'ffprobe'+extname(ffmpeg)))
  const src=await probe(ffprobe,video,signal),v=interval(src.video),a=src.audio.length?interval(src.audio):null
  if(src.streams.some(s=>s.codec_type==='audio')&&!a)return fail('Audio stream lacks verified time')
  const end=Math.min(v.end,v.start+(partialWindow.lastVideoMono-partialWindow.startMono)/1000,a?.end??Infinity)
  const eligible=src.video.filter(f=>f.end<=end+eps&&f.start>=Math.max(v.start,a?.start??v.start)-eps)
  if(eligible.length<2)return fail('No usable common video interval')
  const bound=interval(eligible),duration=bound.end-bound.start
  const ext=extname(video),kind=ext==='.mp4'?'mp4':'webm';scratch=join(dir,'partial-'+randomUUID()+ext)
  // Keep original encoded video packets; native seek/remux is accepted only
  // when decoded frames and their relative PTS equal the exact qualified set.
  async function render(audioStart,audioEnd){
   active();
   const args=['-nostdin','-v','error','-y','-copyts','-i',video,'-ss',String(bound.start),'-t',String(duration),'-map','0:v:0','-c:v','copy','-copytb','1']
   if(a)args.push('-map','0:a:0','-af','atrim=start='+audioStart+':end='+audioEnd+',asetpts=PTS-'+bound.start+'/TB','-c:a',kind==='mp4'?'aac':'libopus');else args.push('-an')
   if(kind==='mp4')args.push('-movie_timescale','1000000');args.push(scratch);await run(ffmpeg,args,{windowsHide:true,maxBuffer:1024*1024,signal});return probe(ffprobe,scratch,signal)
  }
  let out=await render(bound.start,bound.end),ov=interval(out.video),oa=out.audio.length?interval(out.audio):null
  const tickOf=(o,k)=>Math.max(eps,...o.streams.filter(s=>s.codec_type===k).map(s=>{const [n,d]=s.time_base.split('/').map(Number);return n/d}))
  // Native audio codec/container quantization can round the final decoded sample
  // beyond the selected video. Correct by the measured overrun and one native
  // timestamp tick, then independently verify the result again.
  if(a&&oa&&(oa.end>ov.end+eps||oa.start<ov.start-eps)){
   const at=tickOf(out,'audio'),start=bound.start+Math.max(0,ov.start-oa.start)+(oa.start<ov.start-eps?at:0),end=bound.end-Math.max(0,oa.end-ov.end)-(oa.end>ov.end+eps?at:0)
   if(end<=start)return fail('No common native audio interval');
   out=await render(start,end);ov=interval(out.video);oa=out.audio.length?interval(out.audio):null
  }
  const tick=tickOf(out,'video')
  if(out.video.length!==eligible.length||out.video.some((f,i)=>Math.abs(f.start-ov.start-(eligible[i].start-bound.start))>tick+eps))return fail('Native trim changed video frame timing')
  if(a&&(!oa||oa.end>ov.end+eps||oa.start<ov.start-eps))return fail('Native audio extends outside verified video interval')
  const candidate=join(dir,'partial-video'+ext),outputTimeline=join(dir,'partial-timeline.jsonl'),receiptPath=join(dir,'partial-receipt.json')
  active();await rename(scratch,candidate);made.push(candidate);scratch=null;active();
  const validStartMono=partialWindow.startMono+(bound.start-v.start)*1000;const commonEnd=bound.start+Math.min(ov.end-ov.start,oa?oa.end-ov.start:Infinity);const cutoffMono=Math.min(partialWindow.lastVideoMono,partialWindow.startMono+(commonEnd-v.start)*1000)
  const filtered=events.filter(e=>{if(!Array.isArray(e))return false;const observed=e[0]==='preview'&&Array.isArray(e[2])?e[2][0]:e[1];return finite(observed)&&observed<=cutoffMono&&(observed>=validStartMono||['open','clock','recording-start'].includes(e[0]))})
  const bytes=(await stat(candidate)).size, mediaSha=await hash(candidate),sourceTimelineSha=await hash(timeline),sourceMediaSha=await hash(video)
  const lines=[];let cursor=0,seq=0;
  for await(const chunk of createReadStream(candidate,{highWaterMark:1048576})){
   active();const record={id:session.id,seq,events:seq===0?filtered:[],derivedPartial:true,originalPacketCount:rows.length}
   lines.push(JSON.stringify({record,offset:cursor,length:chunk.length,sha256:createHash('sha256').update(chunk).digest('hex'),sourceTimelineSha256:sourceTimelineSha,sourceMediaSha256:sourceMediaSha,derivedPartial:true})+'\n');cursor+=chunk.length;seq++
  }
  if(cursor!==bytes||seq<1)return fail('Unaccounted derived media bytes')
  const t=lines.join('');await writeFile(outputTimeline,t);made.push(outputTimeline);active()
  const receipt={kind:'native-room-capture-partial.v1',source:{video:session.video,bytes:videoBytes,sha256:sourceMediaSha,timelineSha256:sourceTimelineSha,packets:rows.length},candidate:{video:basename(candidate),bytes,sha256:mediaSha,timeline:basename(outputTimeline),timelineSha256:await hash(outputTimeline),videoFrames:out.video.length,videoInterval:ov,audioInterval:oa},observed:{partialWindow,validStartMono,cutoffMono,nativeSourceVideo:v,nativeSourceAudio:a,nativeSelectedVideo:bound,sourceEvents:events.length,retainedEvents:filtered.length,exposureVerified:false,clockBasis:'Browser callback elapsed constrains native decoded PTS; not an exposure clock.'}}
  await writeFile(receiptPath,JSON.stringify(receipt)+'\n');made.push(receiptPath);active();success=true
  return {usable:true,videoPath:candidate,timelinePath:outputTimeline,receiptPath,bytes,indexBytes:Buffer.byteLength(t),next:seq,partialReceipt:receipt}
 }catch(e){return fail(e.message)}finally{if(scratch)await unlink(scratch).catch(()=>{});if(!success)for(const p of made)await unlink(p).catch(()=>{})}
}
