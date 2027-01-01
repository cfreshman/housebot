import {judgeState,jevModel} from './jev.mjs'
import {routingText} from './handler-intelligence.mjs'
import {addressedAgents} from './agent-directory.mjs'
import {directRecipient,cloudRecipient,eligibleManualCheck} from '../messages/site/public/manual-recipient.mjs'
const probability=p=>Number.isFinite(p)&&p>=0&&p<=1
const label=s=>typeof s==='string'&&s.trim()&&s.length<=100&&routingText(s)?s.trim():null
const aliases=r=>Array.isArray(r.monikers)?r.monikers.filter(label):[]
const threshold=.90
export function manualRecipientQuestion({body,selected,dictated=false,rows=[]}){
 const entries=rows.filter(directRecipient).filter(r=>label(r.name))
 const current=entries.find(r=>r.key===selected)
 if(!eligibleManualCheck({row:current,body,enabled:true})||!routingText(body)||entries.length<2)return null
 const addressEntries=entries.map(r=>({key:r.key,row:r,kind:r.key.split('/')[0],aliases:[r.name,...aliases(r)].filter(label).map(s=>s.toLowerCase().trim()),qualifiers:[r.host,r.role].filter(label).map(s=>s.toLowerCase()),preferred:false}))
 if(addressedAgents(body,addressEntries))return null
 const routes=new Map(),agents={},criteria={}
 for(const [i,r] of entries.entries()){
   const name=label(r.name),host=label(r.host),role=label(r.role),ref='agent_'+(i+1)
   routes.set(ref,r.key);agents[ref]={name,...(host?{host}:{}),...(role?{role}:{}),aliases:aliases(r)}
   criteria[ref]=[name,role,host].filter(Boolean).join(' / ')
 }
 const nuance=dictated?' This is speech transcription; a clearly recognizable vocative name may have a transcription error.':''
 return {routes,payload:{model:jevModel,state:{message:routingText(body),agents},questions:{
  clearlyOne:{type:'noul',instructions:'Does the wording of the new message itself clearly speak directly TO exactly one named chat agent in the agents list?'+nuance,criteria:{true:'The message calls out one identifiable agent as its actual addressee, using their name as a vocative or direct call to them.',false:'No explicit addressee, a reference about an agent, an instruction to someone else to contact an agent, a quotation, uncertain name, or two or more intended addressees.'}},
  addressee:{type:'choice',instructions:'Which single named agent is directly called upon by the message itself? Identify the actual addressee, not a specialist able to do the work or an agent being discussed.'+nuance,criteria}
 }}}
}
export async function checkManualRecipient(input,signal,judge=judgeState){
 const q=manualRecipientQuestion(input);if(!q)return null
 try{const result=await judge(q.payload,signal);if(!result?.ok)return null
  const one=result.answers?.clearlyOne,answer=result.answers?.addressee
  if(one?.type!=='noul'||!probability(one.noul)||one.noul<threshold||answer?.type!=='choice'||!q.routes.has(answer.choice))return null
  const p=answer.probabilities?.[answer.choice];if(!probability(p)||p<threshold)return null
  const alternate=q.routes.get(answer.choice);return alternate===input.selected?null:alternate
 }catch{return null}
}
