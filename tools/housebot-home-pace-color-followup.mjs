// Exact color-only Home pace follow-up, using the shared Station visual source.
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review Home pace color anchor '+a.slice(0,80));return s.replace(a,()=>b)};
export const colorApp=s=>one(s,'./housebot-home-283.mjs','./housebot-home-284.mjs');
export const colorVersion=s=>one(s,'2027.01.01.283','2027.01.01.284');
export const colorHTML=s=>colorVersion(one(s,'/housebot/housebot-home-283.css','/housebot/housebot-home-284.css'));
export const colorWorker=s=>one(s,'th-shell-new-host-283','th-shell-new-host-284');
export const colorPlayer=s=>one(s,'./home-station-summary-283.mjs','./home-station-summary-284.mjs');
export const colorSummary=s=>one(s,'./station-summary-visual-283.mjs','./station-summary-visual-284.mjs');
export const colorCSS=(s,css)=>{const i=s.indexOf('/* GENERATED from Station generic gauge CSS, compact card scope. */');if(i<0)throw Error('Review shared visual CSS anchor');return s.slice(0,i)+css};
