// Owner Home music delegates to the same existing Rain provider and typed music operations.
// The owner publisher supplies the authenticated context; the browser cannot choose a principal.
export function createOwnerHomeMusic({authority,ownerCode,activeOwner,musicAction,control,close=()=>{}}){
 if(!authority?.lookup||typeof ownerCode!=='string'||![activeOwner,musicAction,control,close].every(f=>typeof f==='function'))throw Error('Existing owner music authority required');
 let disposed=false;const active=ctx=>!disposed&&ctx?.active?.()===true&&activeOwner()===ownerCode;
 const verify=async ctx=>{if(!active(ctx))return false;if(ctx.viewerId==null)return true;const g=await authority.lookup(ctx.viewerId);return active(ctx)&&g?.viewerId===ctx.viewerId&&g.owner===ownerCode&&g.scope==='housebot-app'};
 return {handles:op=>op==='home.music',async request(req,ctx){if(req?.op!=='home.music'||!await verify(ctx))throw Error('Owner music unavailable');const input=req.input;if(!input||typeof input!=='object'||Array.isArray(input))throw Error('Invalid music input');const {action,...args}=input;const read=action==='status'||action==='stations';if(read&&Object.keys(args).length)throw Error('Invalid music read');const run=async(a,value)=>{if(!await verify(ctx))throw Error('Owner music scope ended');return control(a,value)};const result=await musicAction(read?'music_status':'music_control',read?{stations:action==='stations'}:{action,...args},run,{active:()=>active(ctx)});if(!await verify(ctx))throw Error('Owner scope ended');return result},close(){disposed=true;return close()}};
}
