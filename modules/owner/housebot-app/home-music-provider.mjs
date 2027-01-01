// Owner Home music delegates to the same existing Rain provider and typed music operations.
// The owner publisher supplies the authenticated context; the browser cannot choose a principal.
export function createOwnerHomeMusic({authority,ownerCode,activeOwner,musicAction,control,summary=null,close=()=>{}}){
 if(!authority?.lookup||typeof ownerCode!=='string'||![activeOwner,musicAction,control,close].every(f=>typeof f==='function'))throw Error('Existing owner music authority required');
 let disposed=false;const active=ctx=>!disposed&&ctx?.active?.()===true&&activeOwner()===ownerCode;
 const verify=async ctx=>{if(!active(ctx))return false;if(ctx.viewerId==null)return true;const g=await authority.lookup(ctx.viewerId);return active(ctx)&&g?.viewerId===ctx.viewerId&&g.owner===ownerCode&&g.scope==='housebot-app'};
 return {handles:op=>op==='home.music'||op==='home.summary',async request(req,ctx){if(!['home.music','home.summary'].includes(req?.op)||!await verify(ctx))throw Error('Owner Home unavailable');const input=req.input;if(req.op==='home.summary'){if(typeof summary!=='function'||!input||typeof input!=='object'||Array.isArray(input)||Object.keys(input).length)throw Error('Invalid Home summary input');const result=await summary();if(!await verify(ctx))throw Error('Owner scope ended');return result;}if(!input||typeof input!=='object'||Array.isArray(input))throw Error('Invalid music input');const {action,...args}=input;const read=action==='status'||action==='stations';if(read&&Object.keys(args).length)throw Error('Invalid music read');const run=async(a,value)=>{if(!await verify(ctx))throw Error('Owner music scope ended');return control(a,value)};const result=await musicAction(read?'music_status':'music_control',read?{stations:action==='stations'}:{action,...args},run,{active:()=>active(ctx)});if(!await verify(ctx))throw Error('Owner scope ended');return result},close(){disposed=true;return close()}};
}

// Fixed existing loopback Station read projection. This does not expose a local
// URL or accept an arbitrary path. Preserve the existing Station receipt semantics.
// Existing Station projection produces human labels only, never the configured paths.
// GENERATED label validation from the authoritative Station summary source.
export function humanVolumeLabel(value){
 if(typeof value!=='string'||/[\x00-\x1f\x7f/\\]/.test(value))return null;
 const label=value.trim();if(!label||label.length>64)return null;
 if(/^[A-Za-z]:$/.test(label))return label.toUpperCase();
 if(/^[^:]+ \([A-Za-z]:\)$/.test(label))return label.slice(0,-3)+label.slice(-3).toUpperCase();
 return label.includes(':')?null:label;
}
const legacyVolumeLabel=label=>typeof label==='string'&&(label==='Media host'||label.startsWith('Main · ')&&label.slice(7).split(' / ').every(part=>/^[\p{L}\p{N}][\p{L}\p{N} ._-]*$/u.test(part)));
const acceptedVolumeLabel=value=>humanVolumeLabel(value)??(legacyVolumeLabel(value)?value:null);
export async function readHomeStationSummary({origin,fetchImpl=fetch}){
 const url=new URL(origin);if(url.protocol!=='http:'||url.hostname!=='127.0.0.1')throw Error('Local Station required');
 const response=await fetchImpl(new URL('/api/station-summary',url),{cache:'no-store',redirect:'error',signal:AbortSignal.timeout(4000)});
 if(!response.ok)throw Error('Station summary unavailable');
 const data=await response.json(),volumes=(Array.isArray(data?.volumes)?data.volumes:[]).filter(v=>acceptedVolumeLabel(v?.label)&&Number.isSafeInteger(v.total)&&v.total>0&&Number.isSafeInteger(v.free)&&v.free>=0&&v.free<=v.total).map(({label,total,free})=>({label:acceptedVolumeLabel(label),total,free}));
 const sample=data?.providers?.codex,w=Array.isArray(sample?.value?.windows)?sample.value.windows.find(x=>x.minutes===10080):null,providers={};
 if(Number.isFinite(sample?.at)&&w&&Number.isFinite(w.remaining)&&w.remaining>=0&&w.remaining<=100&&Number.isFinite(w.resetsAt))providers.codex={at:sample.at,value:{windows:[{minutes:10080,remaining:w.remaining,resetsAt:w.resetsAt}]}};
 const theme=normalizeSolarTheme(data?.theme);return {providers,volumes,...(theme?{theme}:{})};
}

function normalizeSolarTheme(value){
 if(!value||!['fluctuating','sun','custom'].includes(value.mode))return null;
 if(value.mode==='custom'&&(!Number.isFinite(value.hue)||value.hue<0||value.hue>360))return null;
 return {mode:value.mode,hue:value.mode==='custom'?Math.round(value.hue):null};
}
