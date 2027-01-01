// Station owner invitations and public device locators have different authority.
// Accept only explicitly configured exact home targets; never rewrite an origin.
const grantPattern=/^#pair=([A-Za-z0-9_-]{43})$/
function safeHome(u){return u.protocol==='https:'||(u.protocol==='http:'&&['127.0.0.1','localhost','[::1]'].includes(u.hostname))}
function exactTarget(raw){try{const u=new URL(raw);return safeHome(u)&&!u.username&&!u.password&&['/','/housebot/'].includes(u.pathname)&&u.href===u.origin+u.pathname?u.href:null}catch{return null}}
export function ownerTargetsForOrigin(origin){try{const u=new URL(origin);if(!safeHome(u)||u.origin!==origin)return [];return [u.origin+'/',u.origin+'/housebot/']}catch{return []}}
export function stationOwnerInvitation(raw,targets){
 if(typeof raw!=='string'||!Array.isArray(targets))return null
 try{const u=new URL(raw),match=grantPattern.exec(u.hash),target=u.origin+u.pathname;
  if(!match||!safeHome(u)||u.username||u.password||u.href!==target+u.hash||!targets.some(x=>exactTarget(x)===target))return null;
  return {kind:'station-owner',url:u.href,origin:u.origin,path:u.pathname,grant:match[1]}
 }catch{return null}
}
export function stationGrantFromHash(hash){return grantPattern.exec(hash||'')?.[1]??null}
