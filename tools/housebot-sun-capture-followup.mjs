// Exact 285 capture/style and solar followup, preserving historical byte receipts.
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review 285 anchor '+a.slice(0,80));return s.replace(a,()=>b)};
export const solarEntry=s=>one(s,'/housebot/housebot-sun-271.js','/housebot/housebot-sun-285.js');
export const ownerEntry=s=>one(solarEntry(s),'2027.01.01.284','2027.01.01.285');
export const captureLauncher=s=>one(one(s,"import('./room-capture.mjs')","import('./room-capture-285.mjs')"),'openRoomCapture({newClient:captureClient,identity})','openRoomCapture({newClient:captureClient,request,identity})');
export const solarSource=(station,wrapper)=>{const begin='/* BEGIN SHARED SOLAR RENDERER */',end='/* END SHARED SOLAR RENDERER */';if(station.split(begin).length!==2||station.split(end).length!==2)throw Error('Review shared solar block');const block=station.split(begin)[1].split(end)[0];return one(wrapper,'/*__HB_STATION_SOLAR_SOURCE__*/\n',block.slice(1))};
export const capture285=(s,patch)=>{const lines=s.match(/[^\n]*\n|[^\n]+$/g)||[];for(const [i,j,before,after] of [...patch].reverse()){if(lines.slice(i,j).join('')!==before)throw Error('Review exact capture/style patch preimage');lines.splice(i,j-i,after)}return lines.join('')};
