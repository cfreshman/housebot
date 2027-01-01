// Opt-in local conversation replay. The model cannot supply arbitrary history timestamps.
import {execFile as launch} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {transcribeNemotron} from './pc-nemotron.mjs'
const SOURCE='pc-mic-echo-cancelled',WINDOW_MS=30000,pcmRate=16000
const validMs=n=>Number.isSafeInteger(n)&&n>=0
const same=(a,b)=>a?.session===b?.session&&a?.turn===b?.turn
const gap=(from,to,reason)=>({from,to,reason})
const parseTime=s=>typeof s==='string'?Date.parse(s):NaN
export function createCleanReplayReader({python,brokerDir,state,execFile=launch}){
 const path=fileURLToPath(new URL('./housebot_retranscribe_audio.py',import.meta.url))
 return (from,to)=>new Promise((resolve,reject)=>{
   execFile(python,['-B',path,'--broker-dir',brokerDir,'--state',state,'--start-ms',String(from),'--end-ms',String(to)],
   {windowsHide:true,timeout:20000,maxBuffer:2500000},(error,out)=>{
     if(error)return reject(Error('Cleaned replay unavailable'))
     try{resolve(JSON.parse(out))}catch{reject(Error('Invalid cleaned replay receipt'))}
   })
 })
}
// Explicit consent needs to be derived by the receiver from a genuine owner request,
// not from a model's self-asserted argument. Scope is only the current conversation.
export function createRetranscriptionCursor({readInterval,recognize=transcribeNemotron}){
 let session=null,lastEnd=null,current=null
 function clear(){session=lastEnd=current=null}
 function markCapture({session:s,turn:t,startAt,endAt,timingContinuous}){
   if(!s||!t||timingContinuous!==true||!validMs(startAt)||!validMs(endAt)||endAt<=startAt)return false
   if(s!==session){session=s;lastEnd=null;current=null}
   if(current?.turn===t)return false
   const start=lastEnd??startAt
   if(endAt<=start)return false
   current={session:s,turn:t,startAt:start,endAt,captureStartAt:startAt,priorEnd:lastEnd,committed:false}
   return true
 }
 function commit({session:s,turn:t}){
   if(!same(current,{session:s,turn:t})||current.committed)return false
   current.committed=true;lastEnd=current.endAt
   return true
 }
 async function retranscribe({session:s,turn:t,explicitOwnerRequest=false,active=()=>false,prefixOnly=false,collectPCM=false}){
   if(!explicitOwnerRequest||!active()||!same(current,{session:s,turn:t}))throw Error('No current owner-authorized replay')
   const target=current
   if(prefixOnly&&(target.priorEnd===null||target.priorEnd>=target.captureStartAt))return null
   const requestedEnd=prefixOnly?target.captureStartAt:target.endAt
   const assertCurrent=()=>{if(!active()||current!==target)throw Error('Replay was interrupted')}
   const output={source:SOURCE,requestedStartMs:target.startAt,requestedEndMs:requestedEnd,segments:[],gaps:[]}
   try{
   for(let from=target.startAt;from<requestedEnd;){
     const to=Math.min(requestedEnd,from+WINDOW_MS)
     assertCurrent()
     let r
     try{r=await readInterval(from,to)}catch{assertCurrent();output.gaps.push(gap(from,to,'cleaned-history-unavailable'));from=to;continue}
     assertCurrent()
     if(r?.source!==SOURCE||r.requestedStartMs!==from||r.requestedEndMs!==to||!Array.isArray(r.spans))throw Error('Unexpected replay scope')
     let cursor=from
     for(const span of r.spans){
       assertCurrent()
       const lo=parseTime(span.startAt),hi=parseTime(span.endAt)
       if(span.source!==SOURCE||!validMs(lo)||!validMs(hi)||hi<=lo||lo<from-1||hi>to+1||
          !Number.isSafeInteger(span.sampleCount)||span.sampleCount<=0||span.sampleCount>pcmRate*30||
          typeof span.pcmBase64!=='string'||Math.abs(span.sampleCount/16-(hi-lo))>2)throw Error('Invalid replay coverage')
       if(lo>cursor)output.gaps.push(gap(cursor,lo,'cleaned-history-gap'))
       const overlap=Math.max(0,cursor-lo)
       const pcm=Buffer.from(span.pcmBase64,'base64')
       try{
         if(pcm.length!==span.sampleCount*2)throw Error('Unexpected replay sample count')
         if(collectPCM){output.segments.push({startAt:span.startAt,endAt:span.endAt,sampleCount:span.sampleCount,overlapMs:overlap,cadenceOnlyJoins:span.cadenceOnlyJoins??null,pcm:Buffer.from(pcm)});continue}
         if(pcm.length<6400){output.gaps.push(gap(lo,hi,'too-short-for-local-asr'));continue}
         let text
         try{text=await recognize(pcm,{active:()=>active()&&current===target})}catch{assertCurrent();output.gaps.push(gap(lo,hi,'local-asr-unavailable'));continue}
         assertCurrent()
         output.segments.push({startAt:span.startAt,endAt:span.endAt,sampleCount:span.sampleCount,
                              overlapMs:overlap,cadenceOnlyJoins:span.cadenceOnlyJoins??null,text:String(text??'')})
       }finally{pcm.fill(0);span.pcmBase64='';cursor=Math.max(cursor,hi)}
     }
     if(cursor<to)output.gaps.push(gap(cursor,to,'cleaned-history-gap'))
     from=to
   }
   }catch(error){
     for(const segment of output.segments)segment.pcm?.fill(0)
     assertCurrent()
     output.segments=[]
     output.gaps=[gap(target.startAt,requestedEnd,'invalid-cleaned-history-receipt')]
   }
   output.status=output.segments.length?(output.gaps.length?'partial':'complete'):'unavailable'
   return output
 }
 return {markCapture,commit,retranscribe,clear}
}
