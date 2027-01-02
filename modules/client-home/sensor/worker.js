// Sensor app owns its own narrower cache, no media/credentials cached.
const VERSION='37',C='housebot-portable-sensor-v37';const P=['/housebot/sensor/device-names.mjs','/housebot/sensor/pair-code.mjs','/housebot/sensor/display-pair.mjs','/jsQR.js',"/housebot/sensor/hybrid-kiosk-mirror.mjs?v=29","/housebot/sensor/direct-kiosk-client.mjs","/housebot/sensor/kiosk-data-contract.mjs","/housebot/sensor/kiosk-direct-datachannel.mjs","/housebot/sensor/kiosk/visualizer.js?v=21","/housebot/sensor/kiosk/particle.frag","/housebot/sensor/kiosk/particle.vert","/housebot/sensor/kiosk/three/build/three.core.js","/housebot/sensor/kiosk/three/build/three.module.js","/housebot/sensor/kiosk/three/examples/jsm/postprocessing/EffectComposer.js","/housebot/sensor/kiosk/three/examples/jsm/postprocessing/MaskPass.js","/housebot/sensor/kiosk/three/examples/jsm/postprocessing/OutputPass.js","/housebot/sensor/kiosk/three/examples/jsm/postprocessing/Pass.js","/housebot/sensor/kiosk/three/examples/jsm/postprocessing/RenderPass.js","/housebot/sensor/kiosk/three/examples/jsm/postprocessing/ShaderPass.js","/housebot/sensor/kiosk/three/examples/jsm/postprocessing/UnrealBloomPass.js","/housebot/sensor/kiosk/three/examples/jsm/shaders/CopyShader.js","/housebot/sensor/kiosk/three/examples/jsm/shaders/LuminosityHighPassShader.js","/housebot/sensor/kiosk/three/examples/jsm/shaders/OutputShader.js",'/housebot/sensor/','/housebot/sensor/app.mjs?v=37','/housebot/sensor/sensors.mjs?v=36','/housebot/sensor/style.css?v=10','/housebot/sensor/connect.mjs?v=2','/housebot/sensor/manifest.webmanifest','/housebot/sensor/sensor-app-settings.mjs','/housebot/sensor/sensor-client.mjs','/housebot/sensor/sensor-protocol.mjs','/housebot/sensor/sensor-producers.mjs?v=35','/housebot/sensor/portable-camera.mjs?v=35','/housebot/sensor/surface-mirror.mjs?v=29','/housebot/sensor/surface-publisher.mjs','/housebot/sensor/surface-receiver.mjs','/housebot/sensor/pwa-update.mjs','/housebot/sensor/pcm-tap-worklet.js?v=2','/housebot/sensor/livekit-source-loader.mjs','/housebot/sensor/sensor-browser-livekit-producer.candidate.mjs?v=33','/housebot/sensor/paired-browser-livekit-source.simulcast-candidate.mjs',"/housebot/sensor/sensor-browser-audio-producer.final-candidate.mjs","/housebot/sensor/direct-owner-mic-pcm-sender.clock-safe-candidate.mjs","/housebot/sensor/owner-mic-pcm-tap.mjs","/housebot/sensor/owner-mic-pcm-worklet.js","/housebot/sensor/paired_audio_publisher.mjs","/housebot/sensor/paired_audio_source_contract.mjs"];self.addEventListener('install',e=>e.waitUntil((async()=>{const c=await caches.open(C);for(const p of P){const r=await fetch(p,{cache:'no-store'});if(!r.ok)throw Error('Incomplete update: '+p);await c.put(p,r)}await self.skipWaiting()})()));self.addEventListener('activate',e=>e.waitUntil((async()=>{for(const k of await caches.keys())if(k.startsWith('housebot-portable-sensor-')&&k!==C)await caches.delete(k);await self.clients.claim()})()));self.addEventListener('fetch',e=>{const u=new URL(e.request.url),p=u.pathname+u.search;if(e.request.method!=='GET'||u.origin!==location.origin||!P.includes(p))return;e.respondWith(fetch(e.request).catch(async()=>await (await caches.open(C)).match(p)||Response.error()))});




;self.addEventListener('message',e=>{if(e.data?.type==='release')e.ports[0]?.postMessage({version:VERSION})});











