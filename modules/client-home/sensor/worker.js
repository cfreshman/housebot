// Sensor app owns its own narrower cache, no media/credentials cached.
const VERSION='16',C='housebot-portable-sensor-v16';const P=['/housebot/sensor/','/housebot/sensor/app.mjs?v=16','/housebot/sensor/sensors.mjs?v=16','/housebot/sensor/style.css?v=6','/housebot/sensor/connect.mjs?v=2','/housebot/sensor/manifest.webmanifest','/housebot/sensor/sensor-client.mjs','/housebot/sensor/sensor-protocol.mjs','/housebot/sensor/sensor-producers.mjs','/housebot/sensor/portable-camera.mjs','/housebot/sensor/surface-mirror.mjs','/housebot/sensor/surface-publisher.mjs','/housebot/sensor/surface-receiver.mjs','/housebot/sensor/pwa-update.mjs','/housebot/sensor/pcm-tap-worklet.js?v=2'];self.addEventListener('install',e=>e.waitUntil((async()=>{const c=await caches.open(C);for(const p of P){const r=await fetch(p,{cache:'no-store'});if(!r.ok)throw Error('Incomplete update: '+p);await c.put(p,r)}await self.skipWaiting()})()));self.addEventListener('activate',e=>e.waitUntil((async()=>{for(const k of await caches.keys())if(k.startsWith('housebot-portable-sensor-')&&k!==C)await caches.delete(k);await self.clients.claim()})()));self.addEventListener('fetch',e=>{const u=new URL(e.request.url),p=u.pathname+u.search;if(e.request.method!=='GET'||u.origin!==location.origin||!P.includes(p))return;e.respondWith(fetch(e.request).catch(async()=>await (await caches.open(C)).match(p)||Response.error()))});




;self.addEventListener('message',e=>{if(e.data?.type==='release')e.ports[0]?.postMessage({version:VERSION})});









