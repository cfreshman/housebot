// Browser inventory only. Never request permission or emit a browser hardware ID.
export async function discover(media=navigator.mediaDevices, screenAvailable=!!globalThis.screen) {
 const kinds={audioinput:'microphone',videoinput:'camera',audiooutput:'speaker'}
 const rows=await media?.enumerateDevices?.()??[]
 const counts=new Map(),caps=[]
 for(const row of rows){
  const kind=kinds[row.kind]
  if(!kind)continue
  const n=1+(counts.get(kind)??0)
  counts.set(kind,n)
  caps.push({kind,key:kind+'-'+(n===1?'main':n)})
 }
 if(screenAvailable)caps.push({kind:'display',key:'display-main'})
 return caps
}
