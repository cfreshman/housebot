// Same-origin local Station only, no public or mirrored guest route.
const local=new Set(['127.0.0.1','::1','::ffff:127.0.0.1']);
const headers={'Content-Type':'application/json; charset=utf-8','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'};
const send=(res,status,data)=>{res.writeHead(status,headers);res.end(JSON.stringify(data))};
function sameOrigin(req){try{const u=new URL(req.headers.origin);return u.protocol==='http:'&&['127.0.0.1','localhost','[::1]'].includes(u.hostname)&&u.host===req.headers.host&&(!req.headers['sec-fetch-site']||req.headers['sec-fetch-site']==='same-origin')}catch{return false}}
export function checkedFeedRows(result){
 if(!Number.isSafeInteger(result?.asOf)||!Array.isArray(result.events))throw Error('Feed unavailable');
 let previous=-Infinity;const seen=new Set(),events=[];
 for(const row of result.events){
  if(typeof row.id!=='string'||seen.has(row.id)||typeof row.label!=='string'||!row.label.trim()||!Number.isSafeInteger(row.at)||row.at<previous||row.at<result.asOf-86400000||row.at>result.asOf)throw Error('Feed unavailable');
  seen.add(row.id);previous=row.at;events.push({id:row.id,label:row.label,at:row.at});
 }
 return {asOf:result.asOf,events};
}
export async function housebotGuestFeedRoute(req,res,fetcher=fetch){
 if(new URL(req.url,'http://127.0.0.1').pathname!=='/api/housebot/guest-feeds')return false;
 if(!local.has(req.socket.remoteAddress)||req.method!=='POST'||!sameOrigin(req)||!/^application\/json(?:;|$)/i.test(req.headers['content-type']||'')){send(res,403,{error:'Local Station request required'});return true}
 try{let n=0,parts=[];for await(const chunk of req){n+=chunk.length;if(n>2048)throw Error();parts.push(chunk)}const input=JSON.parse(Buffer.concat(parts).toString('utf8'));if(input?.action!=='list'||Object.keys(input).length!==1)throw Error()}
 catch{send(res,400,{error:'Invalid request'});return true}
 try{const r=await fetcher('http://127.0.0.1:18784/guest-feeds',{method:'POST',headers:{Accept:'application/json','Content-Type':'application/json'},body:'{"action":"list"}',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(10000)});if(!r.ok)throw Error();send(res,200,checkedFeedRows(await r.json()))}
 catch{send(res,503,{error:'Feed unavailable'})}return true;
}
