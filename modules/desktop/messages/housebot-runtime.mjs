import {randomUUID} from 'node:crypto'
import {readFileSync,writeFileSync,existsSync,appendFileSync} from 'node:fs'
import {join} from 'node:path'
import {execFile} from 'node:child_process'
import {promisify} from 'node:util'
import {fileURLToPath} from 'node:url'
import {resolveDesktopExecutable} from '../control/desktop.mjs'
import {timerAction,rainTimers} from '../control/rain-timers.mjs'
import {createCleanReplayReader,createRetranscriptionCursor} from './housebot-retranscription.mjs'
import {createGroupIntercomVoice} from '../Housebot/intercom/group-voice-controls.mjs'
import {createHousebotConversation} from './housebot-conversation.mjs'
import {createRainConversationSpeaker} from './housebot-adapters.mjs'
import {createPocketStreamSpeaker} from '../Housebot/intercom/pocket-tts-stage/pocket-speaker.mjs'
import {createWakeCue,createSleepCue,createThinkingCue} from './housebot-wake-cue.mjs'
import {createNativeFeedback,routeFeedback} from './housebot-native-feedback.mjs'
import {createDuckingLease} from './housebot-duck.mjs'
const exec=promisify(execFile)
const repo=fileURLToPath(new URL('../',import.meta.url))
const model='gpt-6-luna',thinking='medium'
async function locate(preferred){
 return resolveDesktopExecutable(preferred,{discover:async()=>{
 const shell=join(process.env.SystemRoot,'System32','WindowsPowerShell','v1.0','powershell.exe')
 const {stdout}=await exec(shell,['-NoProfile','-NonInteractive','-Command','(Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1).InstallLocation'],{windowsHide:true,timeout:15000})
 return join(stdout.trim(),'app','resources','codex.exe')
 }})
}
export function housebotRuntime({root,decoder,active,stream,recognize,recognizeFinal,groupIntercom=null}){
 const marker=join(repo,'work','housebot-wake','conversation-active.json')
 if(!existsSync(marker))return null
 const settings=JSON.parse(readFileSync(marker,'utf8'))
 if(settings.active!==true||!['agents','codex'].includes(settings.backend)||settings.model!==model||settings.thinking!==thinking||!(Number.isFinite(settings.threshold)&&settings.threshold>0&&settings.threshold<=1))return null
 const mcpPath=join(repo,'HousebotConversation','mcp-entry.cjs')
 const schemaPaths=[mcpPath,join(repo,'mcp.cjs'),join(repo,'project-tools.cjs'),join(repo,'control','owner-cli.cjs'),join(repo,'HousebotConversation','sense-tools.cjs')]
 const env={HOUSEBOT_EVIDENCE_PYTHON:settings.evidence.python,HOUSEBOT_EVIDENCE_SCRIPT:settings.evidence.script,HOUSEBOT_EVIDENCE_STATE:settings.evidence.state,HOUSEBOT_EVIDENCE_REPO:settings.evidence.repo}
 let provider=null,loading=null,warming=null,turnSerial=Promise.resolve()
 async function getProvider(){
 if(provider)return provider
 if(loading)return loading
 loading=(async()=>{
 if(settings.backend==='agents'){
 const {createAgentsProvider}=await import('../HousebotConversation/agents-provider.mjs')
 return createAgentsProvider({mcpPath,schemaPaths,mcpEnv:env,keyFile:settings.keyFile,announceAction:({text,active})=>speaker({text,id:randomUUID(),active}),onToolReceipt:value=>{try{appendFileSync(join(root,'housebot-voice-tv-trace.jsonl'),JSON.stringify({sessionStartedAt,turnStartedAt,...value})+'\n')}catch{}},onProgress:value=>{
   if(value.kind!=='final')return;
   // Latest tool receipt only: no microphone audio, transcript or model reasoning.
   try{writeFileSync(join(root,'housebot-voice-tool-receipt.json'),JSON.stringify({at:Date.now(),sessionStartedAt,turnStartedAt,toolCalls:value.toolCalls,elapsedMs:value.elapsedMs,toolCompletionMs:value.toolCompletionMs,usage:value.usage}))}catch{}
 }})
 }
 const {createAppServerProvider,schemaDigest}=await import('../HousebotConversation/appserver-provider.mjs')
 const config=JSON.parse(readFileSync(join(root,'dispatch','desktop.json'),'utf8').replace(/^\uFEFF/,''))
 const executable=await locate(config.executable)
 return createAppServerProvider({executable,mcpPath,cwd:join(repo,'HousebotConversation'),mcpEnv:env,digest:()=>schemaDigest(schemaPaths)})
 })()
 try{provider=await loading;return provider}finally{loading=null}
 }
 // Reversible feature-level rollback without changing the owner's Jarvis pause.
 // No marker means use the verified typed group voice and program duck.
 const managedVoiceEnabled=()=>!existsSync(join(repo,'work','housebot-wake','managed-voice.disabled'))
 const duck=createDuckingLease({path:join(root,'jarvis-program-duck.json'),active:()=>active()&&managedVoiceEnabled()})
 let sessionStartedAt=null,turnStartedAt=null,endedAt=null
 const onState=value=>{
 duck.update(value)
 const now=value.at
 if(value.phase==='conversation-idle'&&!sessionStartedAt){sessionStartedAt=now;endedAt=null;if(value.context!=='intercom')warming=getProvider().then(p=>p.warm()).catch(()=>{})}
 if(value.phase==='listening')turnStartedAt=now
 if(value.phase==='waiting'){if(sessionStartedAt){if(provider?.interruptConversation)provider.interruptConversation();else provider?.resetConversation()}endedAt=now;sessionStartedAt=null;turnStartedAt=null}
 try{writeFileSync(join(root,'housebot-conversation-status.json'),JSON.stringify({...value,sessionStartedAt,turnStartedAt,endedAt}))}catch{}
 }
 const speaker=createRainConversationSpeaker({timerAction,rainTimers,managedVoice:managedVoiceEnabled,streamSpeak:createPocketStreamSpeaker({route:'housebot-voice'})})
 const groupVoice=groupIntercom?createGroupIntercomVoice({...groupIntercom,announce:({text,active})=>speaker({text,id:randomUUID(),active})}):null
 // Explicit owner-selected exact output, independent of default/group device.
 // Existing fixed Rain physical cue remains fallback only before any native dispatch.
 let feedback=null
 try{
   const cfg=JSON.parse(readFileSync(join(repo,'work','housebot-wake','feedback.json'),'utf8'))
   if(cfg.route==='box-wasapi'&&cfg.enabled===true){
     const executable=join(repo,'WindowsSpeakerFeedback','bin','Release','net9.0','WindowsSpeakerFeedback.exe')
     if(existsSync(executable))feedback=createNativeFeedback({executable,endpointUid:cfg.endpointUid,onReceipt:value=>{
       try{writeFileSync(join(root,'jarvis-feedback-receipt.json'),JSON.stringify({...value,at:Date.now()}))}catch{}
     }})
   }
 }catch{}
 const wakeCue=routeFeedback(feedback,createWakeCue({rainTimers}),'wake')
 const sleepCue=routeFeedback(feedback,createSleepCue({rainTimers}),'sleep')
 const thinkingCue=routeFeedback(feedback,createThinkingCue({rainTimers}),'thinking')
 const replayCursor=createRetranscriptionCursor({readInterval:createCleanReplayReader({python:settings.evidence.python,brokerDir:join(settings.evidence.repo,'research','question-loop-stage'),state:settings.evidence.state})})
 const conversation=createHousebotConversation({replayCursor,openDecoder:stream||((id)=>decoder.service.open(id)),recognize:recognize||(()=>{throw Error('Decoder unavailable')}),recognizeFinal,respond:args=>{const task=turnSerial.then(async()=>{if(groupVoice){const result=await groupVoice({text:args.history.at(-1)?.content,active:args.active});if(result)return result}const p=await getProvider();if(warming)await warming;if(!args.active())throw Error('Conversation closed');return p.respond(args)});turnSerial=task.catch(()=>{});return task},speak:speaker,cue:wakeCue,sleepCue,thinkingCue,onState,onHeard:value=>{
  // The owner requested the actual last heard words and capture level on the local display.
  try{writeFileSync(join(root,'housebot-voice-heard.json'),JSON.stringify(value))}catch{}
 },active})
 return {modelPath:join(repo,'work','housebot-wake','hey_housebot.onnx'),threshold:settings.threshold,conversation,wakeCue,feedback}
}
