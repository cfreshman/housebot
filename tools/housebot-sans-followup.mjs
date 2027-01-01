// Owner and Guest inherit the same existing Station DM Sans. Harness is unchanged.
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review Housebot typography anchor '+a);return s.replace(a,()=>b)};
const link='<link rel="stylesheet" href="/housebot/housebot-sans-280.css">';
export const housebotSansHTML=(s,from)=>one(one(s,'</head>',link+'</head>'),'2027.01.01.'+from,'2027.01.01.280');
export const housebotSansVersion=s=>one(s,'2027.01.01.279','2027.01.01.280');
export const housebotSansWorker=s=>one(s,'th-shell-new-host-279','th-shell-new-host-280');
