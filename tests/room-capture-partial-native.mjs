import {mkdtemp,readFile,writeFile} from 'node:fs/promises';import {tmpdir} from 'node:os';import {join} from 'node:path';import {execFileSync} from 'node:child_process';import {createHash,randomUUID} from 'node:crypto';import assert from 'node:assert/strict';
import {validatePartialCapture} from '../modules/owner/housebot-app/room-capture-partial.mjs';
const root=await mkdtemp(join(tmpdir(),'housebot-partial-fixture-'));
async function fixture(kind,audio=true){
 const dir=await mkdtemp(join(root,kind+'-')),video=join(dir,'video.'+kind),id=randomUUID();
 const args=['-v','error','-y','-f','lavfi','-i','testsrc2=size=160x90:rate=20:duration=2'];
 if(audio)args.push('-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=4');
 args.push('-c:v',kind==='mp4'?'libx264':'libvpx-vp9','-threads','1');
 if(kind==='mp4')args.push('-bf','0');
 if(audio)args.push('-c:a',kind==='mp4'?'aac':'libopus');
 execFileSync('ffmpeg',args.concat(video),{windowsHide:true});
 const b=await readFile(video),h=createHash('sha256').update(b).digest('hex'),events=[['recording-start',100,{startMono:100}],['preview',151,[150,0.05]],['motion',1200,[]],['preview',1601,[1600,1.5]],['motion',1700,[]],['speaker-result',1700,{ok:true}]];
 await writeFile(join(dir,'timeline.jsonl'),JSON.stringify({record:{id,seq:0,mono:1700,utc:1,events},offset:0,length:b.length,sha256:h})+'\n');
 const session={id,video:'video.'+kind,bytes:b.length,next:1},window={basis:'performance-monotonic',startMono:100,lastVideoMono:1600};
 assert.equal((await validatePartialCapture({dir,session,partialWindow:{...window,lastVideoMono:1599}})).usable,false,'false witness');
 const r=await validatePartialCapture({dir,session,partialWindow:window});
 if(r.usable){const d=JSON.parse(await readFile(r.timelinePath,'utf8'));assert.equal(d.record.events.length,r.partialReceipt.observed.cutoffMono>=1600?4:3);assert(!('mono' in d.record));assert.equal(r.partialReceipt.candidate.videoFrames,30);if(audio)assert(r.partialReceipt.candidate.audioInterval.end<=r.partialReceipt.candidate.videoInterval.end);assert.equal(createHash('sha256').update(await readFile(video)).digest('hex'),h,'source changed');}
 return {kind,audio,usable:r.usable,reason:r.reason,receipt:r.partialReceipt};
}
const mp4=await fixture('mp4'),silent=await fixture('mp4',false),webm=await fixture('webm');assert(mp4.usable&&silent.usable&&webm.usable);console.log(JSON.stringify({root,mp4,silent,webm}));
