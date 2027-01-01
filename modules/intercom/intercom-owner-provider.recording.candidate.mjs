// Provider operation wrapper for the existing paired and encrypted Housebot RPC.
// No public Guest request bypass. All external Guest owner calls use PC-side
// existing credential injection; viewer identity is taken only from RPC context.
import {randomUUID} from 'node:crypto';
export function createOwnerIntercomProvider({bridge,ownerRpc,authorizeViewer,selectMic,clock=Date.now,onIncoming=()=>{},consoleOutput=()=>null,onDecision=()=>{},hostStatus=()=>null,audioPreferences=null,acceptedAudioPolicies=null,hostViewPreferences=null,onHostViewChange=()=>{},callLibrary=null,finishRecording=null}){
 let lease=null,consoleAt=0;const notified=new Set();
 const clear=()=>{if(lease){bridge.end(lease.owner);lease.off?.();lease=null}};
 const list=async()=>{const rows=await ownerRpc('owner-real-intercom-list',{});for(const x of rows)if(x.state==='requested'&&!notified.has(x.id)){notified.add(x.id);onIncoming(x)};return rows};
 const liveness=setInterval(()=>{if(lease&&clock()-lease.touched>2500)clear()},250);liveness.unref?.();
 return {
  async provide(req,ctx){
   if(!req.op.startsWith('intercom.owner.'))return undefined;
   const owner=await authorizeViewer(ctx);if(!owner||!ctx.active())throw Error('Paired resident owner required');
   const input=req.input??{},op=req.op.slice('intercom.owner.'.length);const output=consoleOutput(ctx);if(output?.destinationId&&output?.referenceSourceId&&['list','pcm.pull'].includes(op))consoleAt=clock();
   if(op==='calls.list'||op==='calls.audio'){if(!callLibrary)throw Error('Calls library unavailable');const value=op==='calls.list'?callLibrary.list(input):callLibrary.audio(input);if(!ctx.active())throw Error('Owner access ended');return value}
   if(op==='list')return list();
   if(op==='host-video.get'){if(!hostViewPreferences)throw Error('Host view unavailable');return hostViewPreferences.get()}if(op==='host-video.set'){if(!hostViewPreferences)throw Error('Host view unavailable');const result=await hostViewPreferences.set(input);onHostViewChange();return result}if(op==='clock')return {utcMs:clock()};if(op==='settings.get'){if(!audioPreferences)throw Error('Intercom settings unavailable');return audioPreferences.status()}if(op==='settings.set'){if(!audioPreferences)throw Error('Intercom settings unavailable');return audioPreferences.set(input)}
   if(op==='config')return {available:true,output:consoleOutput(ctx)};
   if(op==='decision'){const selected=audioPreferences?audioPreferences.get():{policy:input.policy==='all-known'?'all-known':'call-only',denoise:input.denoise===true};const r=await ownerRpc('owner-real-intercom-decision',{callId:input.callId,decision:input.decision,allowGuestVideo:input.allowGuestVideo===true,...(typeof input.declineReason==='string'?{declineReason:input.declineReason}:{}),...(input.requestAgainWithVideo===true?{requestAgainWithVideo:true}:{})});const choice=r.state==='accepted'&&r.sessionId&&acceptedAudioPolicies?acceptedAudioPolicies.remember(r.sessionId,selected):selected;await onDecision(r,choice);return r.state==='accepted'&&audioPreferences?{...r,audioPolicy:choice}:r}
      if(op==='host.status'){const host=hostStatus();if(!host)return host;let g=null;try{g=await ownerRpc('owner-real-intercom-capabilities',{})}catch{}if(!ctx.active())throw Error('Owner access ended');if(g?.group===true&&g.declineReason===true&&g.requestAgainWithVideo===true&&g.kick===true&&g.end===true)return {...host,groupControls:{group:true,declineReason:true,requestAgainWithVideo:true,kick:true,end:true,mute:g.mute===true}};return host}
   if(op==='grant'&&output?.controlOnly)throw Error('Room host is the selected kiosk');
   if(op==='grant')return ownerRpc('owner-real-intercom-grant',{callId:input.callId});
   if(op==='moderate'){if(typeof input.callId!=='string'||typeof input.participantId!=='string'||typeof input.muted!=='boolean')throw Error('Exact participant required');const g=await ownerRpc('owner-real-intercom-capabilities',{});if(!ctx.active()||g?.mute!==true)throw Error('Moderation unavailable');const r=await ownerRpc('owner-real-intercom-moderate',{callId:input.callId,participantId:input.participantId,muted:input.muted});if(!ctx.active()||r?.moderatedMuted!==input.muted)throw Error('Moderation not confirmed');return r}
   if(op==='kick'){if(typeof input.callId!=='string'||typeof input.participantId!=='string')throw Error('Exact participant required');return ownerRpc('owner-real-intercom-kick',{callId:input.callId,participantId:input.participantId})}
   if(op==='end'){
    let recording=null;
    if(finishRecording)try{recording=await finishRecording(owner,input.callId,()=>ctx.active())}catch{recording={committed:false,reason:'unavailable'}}
    if(!ctx.active())throw Error('Owner access ended');
    if(lease?.owner===owner)clear();
    const result=await ownerRpc('owner-real-intercom-end',{callId:input.callId});
    return recording?{...result,recording}:result;
   }
   if(op==='mic.select')return selectMic(input.micId??null);
   if(op==='pcm.open'){if(output?.controlOnly)throw Error('Kiosk supplies the room host microphone');
    const rows=await list(),r=rows.find(x=>x.id===input.callId&&x.state==='accepted'&&x.sessionId===input.sessionId&&x.epoch===input.epoch);
    if(!r)throw Error('Exact accepted call required');
    const mic=await selectMic(input.micId);
    const choice=audioPreferences?acceptedAudioPolicies?.get(r.sessionId):{policy:input.policy,denoise:input.denoise===true};if(mic?.id!==input.micId||mic?.generation!==input.micGeneration||!choice||!['call-only','all-known'].includes(choice.policy))throw Error('Actual selected room mic and accepted audio policy required');
    const a={sessionId:r.sessionId,epoch:r.epoch,micId:mic.id,micGeneration:mic.generation,policy:choice.policy,denoise:choice.denoise};
    clear();const id=randomUUID(),x={owner,id,callId:r.id,a,touched:clock(),frames:[],off:null,wait:null};lease=x;
    try{await bridge.activate(owner,a);x.off=await bridge.subscribe(owner,a,f=>{if(lease!==x)return;if(x.frames.length>=2)x.frames.shift();x.frames.push(f);x.wait?.()});return {leaseId:id}}catch(e){clear();throw e}
   }
   if(op==='reference.push'){const x=lease,m=input.meta;if(!x||x.owner!==owner||x.id!==input.leaseId||m?.sessionId!==x.a.sessionId||m?.epoch!==x.a.epoch||m?.format!=='f32le-interleaved'||m?.rate!==48000||m?.channels!==2||!Number.isSafeInteger(m.frames)||m.frames<1||m.frames>2048||!Number.isSafeInteger(m.startFrame)||!Number.isSafeInteger(m.sequence)||typeof input.pcm!=='string'||input.pcm.length>22000)throw Error('Invalid accepted reference');const pcm=Buffer.from(input.pcm,'base64');if(pcm.length!==m.frames*8)throw Error('Reference byte lattice');for(let i=0;i<m.frames;i+=512){const n=Math.min(512,m.frames-i);await bridge.reference(owner,x.a,{...m,format:'f32le',frames:n,startFrame:m.startFrame+i,sequence:Math.floor((m.startFrame+i)/512),outputEstimateUtcMs:Number.isFinite(m.outputEstimateUtcMs)?m.outputEstimateUtcMs+i/48:null,discontinuityFrames:i===0?m.discontinuityFrames??0:0},pcm.subarray(i*8,(i+n)*8))}return {accepted:true}}
   if(op==='pcm.close'){if(lease?.id===input.leaseId&&lease.owner===owner)clear();return {closed:true}}
   if(op==='pcm.pull'){
    const x=lease;if(!x||x.id!==input.leaseId||x.owner!==owner)throw Error('PCM lease unavailable');
    x.touched=clock();
    if(!x.frames.length)await new Promise(r=>{const finish=()=>{clearTimeout(t);if(x.wait===finish)x.wait=null;r()};const t=setTimeout(finish,120);x.wait=finish});
    if(lease!==x||!ctx.active())throw Error('PCM lease ended');
    // Batch at most one exact 80ms frame using existing encrypted binary response.
    const f=x.frames.shift();return f?{kind:'intercom-pcm',meta:f.meta,bytes:f.pcm}:{kind:'intercom-wait'};
   }
   throw Error('Unknown intercom owner operation');
  },
  async reconcile(){if(!lease&&!acceptedAudioPolicies?.size())return;try{const rows=await list();acceptedAudioPolicies?.reconcile(rows.filter(r=>r.state==='accepted').map(r=>r.sessionId));const x=lease;if(x&&!rows.some(r=>r.id===x.callId&&r.state==='accepted'&&r.sessionId===x.a.sessionId&&r.epoch===x.a.epoch))clear()}catch{clear()}},
  consoleReady(){return consoleAt>0&&clock()-consoleAt>=0&&clock()-consoleAt<5000},close(){consoleAt=0;clear();clearInterval(liveness)}
 };
}



