// Source-only incumbent owner workspace provider. The hosting service supplies
// an existing authorized capability, not a legacy bearer, phone or desktop role.
const uuid=s=>typeof s==='string'&&/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(s)
const fail=(message,status=400)=>{throw Object.assign(Error(message),{status})}
export function incumbentWorkspace({homeId,authorize,incumbent}){
 if(typeof homeId!=='string'||!homeId||typeof authorize!=='function'||typeof incumbent?.readMessages!=='function'||typeof incumbent?.readBoard!=='function')throw Error('An authorized incumbent provider is required.')
 const check=async ctx=>{
  if(ctx?.homeId!==homeId||ctx?.scope!=='harness.workspace'||ctx?.role!=='owner'||ctx.active?.()!==true||!await authorize(ctx))fail('Owner workspace access unavailable.',403)
 }
 async function run(operation,args={},ctx){
  await check(ctx)
  let result
  switch(operation){
   case 'chat':{
    // Older cursors are original message IDs, not a synthetic numeric rowid.
    // Page budget is exactly the incumbent desktop call limit. Search scans that
    // page only; the caller can continue via its original older cursor.
    const {thread='incumbent',before,query='',limit=40}=args
    if(typeof thread!=='string'||!thread||typeof query!=='string'||!Number.isInteger(limit)||limit<1||limit>40||before!==undefined&&before!==null&&!uuid(before))fail('Invalid history request.')
    const page=await incumbent.readMessages({limit,...(before?{before}:{})},ctx)
    if(!Array.isArray(page?.messages)||page.messages.length>limit)fail('Incumbent history unavailable.',503)
    const ids=new Set()
    for(const m of page.messages){if(!uuid(m?.id)||ids.has(m.id))fail('Invalid incumbent message identity.',503);ids.add(m.id)}
    const entries=page.messages.filter(m=>!m.kind&&typeof m.body==='string'&&(thread==='incumbent'||m.agentKey===thread)&&m.body.toLowerCase().includes(query.toLowerCase())).map(m=>({...m,stage:'stored',thread:m.agentKey??null}))
    result={entries,before:page.messages.length===limit?page.messages[0].id:null,draft:null,nextAfterSequence:page.nextAfterSequence,searchScope:'page',source:'incumbent',capabilities:{draft:false,send:false}}
    break
   }
   case 'chat.delta':{
    const {afterSequence,limit=40}=args
    if(!Number.isSafeInteger(afterSequence)||afterSequence<0||!Number.isInteger(limit)||limit<1||limit>40)fail('Invalid history cursor.')
    const page=await incumbent.readMessages({afterSequence,limit},ctx)
    if(!Array.isArray(page?.messages)||page.messages.length>limit||!Number.isSafeInteger(page.nextAfterSequence))fail('Incumbent history unavailable.',503)
    let cursor=afterSequence
    for(const m of page.messages){if(!uuid(m?.id)||!Number.isSafeInteger(m.seq)||m.seq<=cursor)fail('Invalid incumbent sequence.',503);cursor=m.seq}
    if(page.nextAfterSequence!==cursor)fail('Invalid incumbent cursor.',503)
    result={...page,source:'incumbent'};break
   }
   case 'board':result=await incumbent.readBoard({},ctx);break
   case 'board.get':if(!uuid(args.id))fail('Invalid task ID.');result=await incumbent.readBoard({command:{op:'get',id:args.id}},ctx);break
   case 'board.notes':{
    if(!uuid(args.id)||args.action!=='list'||args.before!==undefined&&(!Number.isSafeInteger(args.before)||args.before<1))fail('Invalid note request.')
    result=await incumbent.readBoard({command:{op:'notes',action:'list',id:args.id,...(args.before?{before:args.before}:{})}},ctx);break
   }
   case 'table.list':{
    const {offset=0,limit=40,includeArchived=false}=args
    if(!Number.isSafeInteger(offset)||offset<0||!Number.isSafeInteger(limit)||limit<1||limit>100||typeof includeArchived!=='boolean')fail('Invalid table directory request.')
    result=await incumbent.readTable({command:{op:'table-list',offset,limit,includeArchived}},ctx);break
   }
   case 'table.read':{
    const {table='table',id,search,offset=0,limit=40}=args
    if(!(table==='table'||table==='all'||uuid(table))||id!==undefined&&!uuid(id)||search!==undefined&&(typeof search!=='string'||search.length>500)||table==='all'&&!search?.trim()||!Number.isSafeInteger(offset)||offset<0||!Number.isSafeInteger(limit)||limit<1||limit>40)fail('Invalid table request.')
    result=await incumbent.readTable({command:{op:'table-read',table,offset,limit,...(id?{id}:{}),...(search!==undefined?{search}:{})}},ctx);break
   }
   case 'table.survey':{
    const table=args.table??'table';if(table!=='table'&&!uuid(table))fail('Invalid table ID.')
    result=await incumbent.readTable({command:{op:'table-survey',table}},ctx);break
   }
   default:fail('This operation is not available through the incumbent owner workspace.',501)
  }
  await check(ctx)
  return result
 }
 return {run,delivery:false,close(){}}
}
// Explicit service-owned operations only. No general MCP dispatch, no request-
// supplied operation names; the caller must supply the already-authorized owner
// read function from the incumbent service, with no credential conversion.
export function incumbentReads(ownerRead){
 if(typeof ownerRead!=='function')throw Error('Incumbent owner read capability required.')
 return {readMessages:(args,ctx)=>ownerRead('phone_messages',args,ctx),readBoard:(args,ctx)=>ownerRead('workspace_board',args,ctx),readTable:(args,ctx)=>ownerRead('workspace_table',args,ctx)}
}
