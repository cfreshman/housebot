// Exact 286/287 capture music lifecycle and texture-speed release history.
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review capture music release anchor '+a.slice(0,70));return s.replace(a,()=>b)};
export const captureVersion=(s,from,to)=>one(s,'./room-capture-'+from+'.mjs','./room-capture-'+to+'.mjs');
export const appVersion=(s,from,to)=>one(s,'2027.01.01.'+from,'2027.01.01.'+to);
export const solar286Entry=s=>one(s,'/housebot/housebot-sun-285.js','/housebot/housebot-sun-286.js');
export const solar286=s=>one(s,'float t=time*.0168','float t=time*.0672');
export const workerVersion=(s,from,to)=>one(s,'th-shell-new-host-'+from,'th-shell-new-host-'+to);
