// The one approved drawing. Paths share vertices, with no stroke or lettering.
const faces=[
 ['top','--brand-primary','512,172 172,368.299 512,564.598 852,368.299'],
 ['left','--status-good','172,368.299 512,564.598 512,852 172,655.701'],
 ['right','--status-bad','512,564.598 852,368.299 852,655.701 512,852']
]
export function mark(tokens=null){
 const color=k=>tokens?tokens[k]:'var('+k+')'
 return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024" class="housebot-mark" aria-hidden="true" focusable="false"><rect width="1024" height="1024" fill="${color('--background')}"/>${faces.map(([side,key,points])=>`<polygon data-brand-face="${side}" points="${points}" fill="${color(key)}"/>`).join('')}</svg>`
}
export const appName=app=>app==='harness'?'housebot harness':'housebot'
export const lockup=app=>`<a class="brand" href="/${app==='harness'?'harness':'housebot'}/">${mark()}<span>${appName(app)}</span></a>`
export function manifestFor(app,background){
 const scope='/'+app+'/'
 return {
  id:scope,name:appName(app),short_name:appName(app),scope,start_url:scope,
  display:'standalone',theme_color:background,background_color:background,
  icons:[192,512,1024].map(size=>({src:scope+'icon-'+size+'.png',sizes:size+'x'+size,type:'image/png',purpose:'any maskable'}))
 }
}
