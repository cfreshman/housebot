/*
 * Opt-in Neutrino-only scope. Fresh MCP child registration without receiver reload.
 * Existing bridge authenticates active paired caller/scheduled assignment before
 * and after local tool call. No endpoint/identity/path supplied by the model.
 */
function registerNeutrinoDecision({mcp,catalogDefinitions,z,connect,address,automationScope,ownerCli,automationRun,readConfig,adapter}){
  // Exact currently configured Neutrino profile is checked by host process metadata.
  const agent=process.env.TURTLE_HARES_AGENT_ID
  if(ownerCli||!agent||process.env.CODEX_THREAD_ID)return false
  let cfg
  try{cfg=readConfig()}catch{return false}
  if(!cfg?.enabled||cfg.agentId!==agent)return false
  async function authorize(signal){
    const key=await connect()
    async function bridge(body){
      const r=await fetch(address+'bridge',{method:'POST',redirect:'error',headers:{'Content-Type':'application/json','X-Orbit-Key':key},
        body:JSON.stringify({...body,...automationScope,caller:agent}),signal})
      const data=await r.json()
      if(!r.ok)throw Error('Active paired Housebot context unavailable.')
      return data
    }
    if(automationRun){
      const active=await bridge({op:'automation_context'})
      if(active.active!==true||active.id!==automationRun||active.agent!=='pi/'+agent)throw Error('Scheduled Neutrino context no longer active.')
    }
    const known=await bridge({op:'housebot_sense',name:'sense_capabilities',input:{}})
    if(!Array.isArray(known.sources))throw Error('Paired sensing context unavailable.')
    return known.sources.map(s=>s.name)
  }
  const d=adapter.definition(z),k=adapter.knowledgeDefinition(z)
  const tools=[[d,false,adapter.queryDecision],[k,true,adapter.queryKnowledge]]; if(cfg.knowledgeProposalsEnabled)tools.push([adapter.proposalDefinition(z),false,adapter.queryProposal]); for(const [def,readOnly,query] of tools){
    catalogDefinitions.push({name:def.name,description:def.description,inputSchema:def.schema,readOnly})
    mcp.registerTool(def.name,{description:def.description,inputSchema:def.schema,
      annotations:{readOnlyHint:readOnly,destructiveHint:false,openWorldHint:false},_meta:{'turtle-hares/paired-scope':{version:1,scope:'paired',effect:!readOnly}}},
      async(args,extra)=>{
        try{
          const sources=await authorize(extra.signal)
          if(def.name==='ask_decision'&&!sources.includes(args.source))throw Error('Unknown current sensing source.')
          const result=await query(z,args,cfg,{signal:extra.signal})
          await authorize(extra.signal)
          return {content:[{type:'text',text:JSON.stringify(result)}]}
        }catch{return {isError:true,content:[{type:'text',text:'Local decision/knowledge evidence unavailable; not a negative observation.'}]}}
      })
  }
  return true
}
module.exports={registerNeutrinoDecision}

