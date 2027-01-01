import {mergeWorkspaceHistory} from './merge-workspace-history.mjs'
// Runs only inside the existing owner publisher after encrypted Housebot RPC
// has authenticated the viewer-specific channel. No account or legacy peer
// credential is minted, read or passed through the browser.
import {incumbentWorkspace,incumbentReads} from './incumbent-workspace.mjs'
export function createHarnessWorkspaceProvider({authority,ownerCode,activeOwner,controllerRead,receiverDispatch=null,roster=null,approvalSupported=false}){
 if(!authority||typeof authority.lookup!=='function'||typeof ownerCode!=='string'||!ownerCode||typeof activeOwner!=='function'||typeof controllerRead!=='function')throw Error('Owner workspace provider unavailable')
 const verified=async (viewer,active)=>{
  if(!viewer||active?.()!==true||activeOwner()!==ownerCode)return false
  const g=await authority.lookup(viewer)
  return active()===true&&activeOwner()===ownerCode&&g?.viewerId===viewer&&g.owner===ownerCode&&g.scope==='housebot-app'
 }
 const space=incumbentWorkspace({homeId:ownerCode,authorize:ctx=>verified(ctx.ownerId,ctx.active),incumbent:incumbentReads(controllerRead)})
 return {handles:op=>op==='harness.workspace',async request(req,ctx){
  if(req?.op!=='harness.workspace'||!await verified(ctx?.viewerId,ctx?.active))throw Error('Owner app enrollment required')
  const {operation,args={}}=req.input??{}
  // Only owner read operations in this release candidate. The underlying
  // controller is a preconfigured local service, not a browser tool selector.
  if(['message','message.status'].includes(operation)){
   if(typeof receiverDispatch!=='function'||ctx.requestEnvelope?.viewerId!==ctx.viewerId)throw Error('Owner workspace delivery unavailable')
   const result=await receiverDispatch(ctx.requestEnvelope)
   if(!await verified(ctx.viewerId,ctx.active))throw Error('Owner scope ended')
   return {result}
  }
  if(operation==='recipients'){
   if(typeof roster!=='function')throw Error('Owner recipient roster unavailable')
   const rows=await roster();if(!await verified(ctx.viewerId,ctx.active))throw Error('Owner scope ended')
   const recipients=rows.map(r=>({key:r.key,name:r.name,available:!r.disabled&&!r.offline,supported:typeof receiverDispatch==='function'&&(r.key==='coordinator'||r.key.startsWith('local/')||r.key.startsWith('mac/')||r.key.startsWith('pi/'))}))
   if(typeof receiverDispatch==='function')recipients.unshift({key:'auto',name:'Auto',available:true,supported:true})
   return {result:recipients}
  }
  const workspaceContext={homeId:ownerCode,ownerId:ctx.viewerId,scope:'harness.workspace',role:'owner',active:ctx.active}
  if(operation==='chat'&&typeof receiverDispatch==='function'){
   if(ctx.requestEnvelope?.viewerId!==ctx.viewerId)throw Error('Owner workspace envelope unavailable')
   const cursor=args.before&&typeof args.before==='object'?args.before:args.before?{legacy:args.before}:{}
   const legacy=cursor.legacy===null?{entries:[],before:null}:await space.run('chat',{...args,before:cursor.legacy},workspaceContext)
   const owner=await receiverDispatch(ctx.requestEnvelope)
   if(!await verified(ctx.viewerId,ctx.active))throw Error('Owner scope ended')
   const result=mergeWorkspaceHistory({legacy,owner,cursor,limit:args.limit??40,thread:args.thread??'incumbent',query:args.query??''});result.capabilities={...result.capabilities,notes:true,tableRead:true,approvals:approvalSupported===true};return {result}
  }
  const result=await space.run(operation,args,workspaceContext);if(operation==='chat')result.capabilities={...result.capabilities,notes:true,tableRead:true,approvals:approvalSupported===true};return {result}
 },close:()=>space.close()}
}
// Uses unchanged existing local controller transport with default normal local
// service context. Do not request privileged owner-cli mode or supply a token.
export function incumbentControllerRead(withController){
 if(typeof withController!=='function')throw Error('Incumbent controller unavailable')
 return (op,args)=>{
  if(op==='phone_messages')return withController(call=>call('phone_messages',args))
  if(op==='workspace_board'&&(!args.command||args.command.op==='get'||args.command.op==='notes'&&args.command.action==='list'))return withController(call=>call('workspace_board',args))
  if(op==='workspace_table'&&['table-list','table-read','table-survey'].includes(args.command?.op))return withController(call=>call('workspace_table',args))
  throw Error('Unsupported incumbent read')
 }
}
