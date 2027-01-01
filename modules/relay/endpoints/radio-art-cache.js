// Public cover bytes only; never cache stream audio, credentials or media state.
export const radioArtCache='th-radio-art-v1'
export function radioArtUrl(input){try{const u=new URL(input);return u.protocol==='https:'&&!u.username&&!u.password&&((u.hostname==='coverartarchive.org'&&/^\/release(?:-group)?\/[a-f0-9-]{36}\/front-500$/i.test(u.pathname))||(u.hostname.endsWith('.mzstatic.com')&&u.pathname.startsWith('/image/thumb/')))}catch{return false}}
export function createRadioArtCache({storage=caches,fetcher=fetch,eligible=radioArtUrl}={}){
 const pending=new Map()
 async function load(request){let cache;try{cache=await storage.open(radioArtCache);const hit=await cache.match(request);if(hit)return hit}catch{}
 const response=await fetcher(request)
 // Opaque is normal for public cross-origin image requests. The image
 // element explicitly invalidates a response that cannot decode.
 if(cache&&(response.ok||response.type==='opaque'))try{await cache.put(request,response.clone())}catch{
   // Browser quota is authoritative; evict one old cover opportunistically.
   try{const keys=await cache.keys();if(keys.length){await cache.delete(keys[0]);await cache.put(request,response.clone())}}catch{}
 }
 return response
 }
 function get(request){const key=request.url;if(!pending.has(key)){const work=load(request);pending.set(key,work);void work.finally(()=>pending.delete(key)).catch(()=>{})}return pending.get(key).then(response=>response.clone())}
 async function invalidate(url){if(!eligible(url))return;try{await pending.get(url);const cache=await storage.open(radioArtCache);await cache.delete(url)}catch{}}
 return {matches:r=>r.method==='GET'&&r.destination==='image'&&eligible(r.url),get,invalidate}
}
