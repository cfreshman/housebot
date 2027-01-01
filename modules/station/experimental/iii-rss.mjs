/** Latest public III Unspam RSS, independently verified metadata and newer spam count. */
const URL='https://iii.social/rss.xml?unspam=1',MAX=256*1024,INTERVAL=30000;
const INDEX='https://iii.social/api/index';
const validId=v=>typeof v==='string'&&/^[a-zA-Z0-9_-]{1,60}$/.test(v);
export function iiiImageReference(value){
 if(typeof value!=='string'||value.length>1200||/[\x00-\x20\x7f\\]/.test(value)||!/^https?:\/\//i.test(value))return null;
 try{const u=new globalThis.URL(value);return ['http:','https:'].includes(u.protocol)&&u.hostname&&!u.username&&!u.password?u.href:null}catch{return null}
}
async function readBody(response,limit,type){
 if(!response.ok||!type.test(response.headers.get('content-type')||''))throw Error('III feed unavailable');
 const reader=response.body.getReader(),parts=[];let size=0;
 try{for(;;){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>limit)throw Error('III response too large');parts.push(Buffer.from(value))}}finally{await reader.cancel().catch(()=>{})}
 return Buffer.concat(parts).toString('utf8');
}
async function index(fetcher,{unspam,limit,cursor,signal}){
 const u=new globalThis.URL(INDEX);u.searchParams.set('sort','new');u.searchParams.set('limit',String(limit));u.searchParams.set('unspam',String(unspam));
 if(cursor)u.searchParams.set('cursor',cursor)
 const r=await fetcher(u.href,{redirect:'error',signal,headers:{Accept:'application/json'}});
 const data=JSON.parse(await readBody(r,MAX,/json/i));if(!Array.isArray(data.items))throw Error('Invalid III index');return data;
}
export async function newerSpamCount(fetcher,anchor,{signal=AbortSignal.timeout(12000)}={}){
 if(!validId(anchor))return null;
 let cursor=null,count=0;const seen=new Set(),ids=new Set();
 do{
  const data=await index(fetcher,{unspam:0,limit:50,cursor,signal});
  for(const item of data.items){
   if(!validId(item?.submissionId)||ids.has(item.submissionId))continue;
   ids.add(item.submissionId);
   if(item.submissionId===anchor)return count;
   // A newer accepted item means the two independent feeds changed mid-read.
   if(item.spamCheckStatus==='checked'&&item.likelyNotSpam===true)return null;
   if(item.spamCheckStatus==='checked'&&item.likelyNotSpam===false)count++;
  }
  cursor=typeof data.nextCursor==='string'&&data.nextCursor?data.nextCursor:null;
  if(cursor&&seen.has(cursor))return null;if(cursor)seen.add(cursor);
 }while(cursor);
 return null; // Never display a partial count when the anchor was not found.
}
export async function readIII(fetcher=fetch){
 const r=await fetcher(URL,{redirect:'error',signal:AbortSignal.timeout(12000),headers:{Accept:'application/rss+xml, application/xml'}});
 const xml=await readBody(r,MAX,/(?:rss|xml)/i);if(/<!DOCTYPE|<!ENTITY/i.test(xml)||!/<rss\b/i.test(xml))throw Error('Invalid RSS');
 let metadata=null;
 try{
  const data=await index(fetcher,{unspam:1,limit:1,signal:AbortSignal.timeout(8000)}),item=data.items[0];
  if(item&&validId(item.submissionId)&&validId(item.pageId)&&typeof item.url==='string'){
   const site=new globalThis.URL(item.url);
   metadata={id:item.submissionId,pageId:item.pageId,url:site.href,icon:iiiImageReference(item.iconUrl),image:iiiImageReference(item.ogImage),unspam:item.spamCheckStatus==='checked'&&typeof item.likelyNotSpam==='boolean'?item.likelyNotSpam:null,newerSpam:null};
   try{metadata.newerSpam=await newerSpamCount(fetcher,item.submissionId)}catch{}
  }
 }catch{}
 return {xml,at:Date.now(),metadata};
}
export function iiiRSS(fetcher=fetch){
 let current=null,running=false;
 async function read(){if(running)return;running=true;try{current=await readIII(fetcher)}catch{}finally{running=false}}
 void read();setInterval(read,INTERVAL).unref();
 return ()=>current;
}
