// HTTP(S) radio URLs only; shared by the paired browser, hub and receiver.
export function radioUrl(value){
 if(typeof value!=='string')return null
 const url=value.trim()
 if(!/^https?:\/\//i.test(url)||new TextEncoder().encode(url).length>1500||/[\x00-\x20\x7f\\]/.test(url))return null
 try{const u=new URL(url);return /^https?:$/.test(u.protocol)&&u.hostname&&!u.username&&!u.password&&new TextEncoder().encode(u.href).length<=1500?u.href:null}catch{return null}
}
export function radioRecent(values){
 const result=[]
 if(Array.isArray(values))for(const value of values){const url=radioUrl(value);if(url&&!result.includes(url))result.push(url);if(result.length===5)break}
 return result
}
export function validRadioSelection(value){return value&&typeof value==='object'&&!Array.isArray(value)&&value.source==='radio'&&Object.keys(value).length===2&&Object.hasOwn(value,'url')&&radioUrl(value.url)===value.url}
