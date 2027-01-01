// MIT upstream: ZiZIGY/GLSLAudioVisualizer, commit 2c4004c3994cf7b03494011e9e7b7bb0f0ec3cd1.
// Renderer adapted to numeric features only. No AudioContext, media element, network music or mic.
import * as THREE from './three/build/three.module.js';
import { EffectComposer } from './three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from './three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from './three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from './three/examples/jsm/postprocessing/OutputPass.js';
export async function mountVisualizer(surface,{onFrame}={}){
const [VERT,FRAG]=await Promise.all(['particle.vert','particle.frag'].map(p=>fetch(new URL(p,import.meta.url)).then(r=>{if(!r.ok)throw Error('shader');return r.text()})));
const canvas=document.createElement('canvas'),gallery=document.createElement('div');canvas.style.cssText='width:100%;height:100%;display:block';gallery.hidden=true;surface.replaceChildren(canvas,gallery);let stopped=false,raf=0;
const preview=false;
const clamp=n=>Math.max(0,Math.min(1,n));
const renderer=new THREE.WebGLRenderer({canvas,alpha:false,antialias:false,powerPreference:'low-power'});
renderer.setClearColor(0x000000,1);
renderer.setPixelRatio(Math.min(window.devicePixelRatio,1.25));
const scene=new THREE.Scene();scene.background=new THREE.Color(0x000000);
const camera=new THREE.OrthographicCamera(-1,1,1,-1,-100,100);camera.position.z=5;
const GRID=512,N=GRID*GRID,geo=new THREE.BufferGeometry(),grid=new Float32Array(N*2),dummy=new Float32Array(N*3);
for(let i=0;i<GRID;i++)for(let j=0;j<GRID;j++){let k=(i*GRID+j)*2;grid[k]=(j/(GRID-1)-.5)*2;grid[k+1]=(i/(GRID-1)-.5)*2}
geo.setAttribute('aGrid',new THREE.BufferAttribute(grid,2));geo.setAttribute('position',new THREE.BufferAttribute(dummy,3));
const palette=['#fa0000','#0066ff'];
const uniforms={
uTime:{value:0},uEnergy:{value:0},uBass:{value:0},uNoiseScale:{value:2.2},uFlowSpeed:{value:.15},
uDisplacement:{value:.95},uBaseRadius:{value:1.4},uBassScale:{value:.90},uPointSize:{value:2.6},uSparkle:{value:1.5},uFeather:{value:.45},
uOpacity:{value:.12},uColorVariance:{value:.25},uSoftness:{value:.12},uColorMode:{value:2},uColorCount:{value:palette.length},
uColors:{value:Array.from({length:16},(_,i)=>new THREE.Color(palette[i]||'#000000'))},uHueSpeed:{value:.05}};
const material=new THREE.ShaderMaterial({vertexShader:VERT,fragmentShader:FRAG,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending,uniforms});
scene.add(new THREE.Points(geo,material));
const composer=new EffectComposer(renderer);
composer.addPass(new RenderPass(scene,camera));composer.addPass(new UnrealBloomPass(new THREE.Vector2(1,1),.065,.22,.03));composer.addPass(new OutputPass());
function resize(){const w=Math.max(1,surface.clientWidth),h=Math.max(1,surface.clientHeight),a=w/Math.max(1,h),cs=(1.4+.90)*1.12;camera.left=-a*cs;camera.right=a*cs;camera.top=cs;camera.bottom=-cs;camera.updateProjectionMatrix();renderer.setSize(w,h,false);composer.setSize(w,h)}
resize();const observer=new ResizeObserver(resize);observer.observe(surface);
let frame={playing:false,bands:[0,0,0,0,0,0]},sBass=0,sEnergy=0,active=false,frameCount=0,lastFeature=0,lastPlaying=0,peakRef=.06,meanRef=.03,visualRef=.001,visualSource=null,lastTick=0;
function accept(v){
  if(typeof v.playing!=='boolean'||!Array.isArray(v.bands)||v.bands.length!==6||v.bands.some(x=>typeof x!=='number'||!Number.isFinite(x)))return;
  const raw=v.visual,visual=v.playing&&raw&&Number.isFinite(raw.rms)&&raw.rms>=0&&raw.rms<=1?{rms:raw.rms,...(Number.isFinite(raw.centroid)&&raw.centroid>=0&&raw.centroid<=5?{centroid:raw.centroid}:{})}:null;
  if(v.source&&v.source!==visualSource){visualSource=v.source;visualRef=.001}
  frame={playing:v.playing,bands:v.bands.map(clamp),visual};lastFeature=performance.now();if(v.playing)lastPlaying=lastFeature;
}
function setMode(on){if(active===on)return;active=on;canvas.style.display=on?'block':'none';gallery.style.visibility=on?'hidden':'visible';surface.dataset.mode=on?'music':'gallery'}
/* BEGIN VISUAL_ONLY_IDLE
 * Pure visual interpolation. Never enters feature frames, audio, recordings or observations. */
function idleVisual(t,dt,bass,energy,weight){
  const strength=Math.max(bass,energy),target=Math.max(0,Math.min(1,(strength-.008)/.12));
  const next=weight+(target-weight)*(1-Math.exp(-dt/(target>weight?.26:1.6)));
  // A purely visual, gently drifting six-tone envelope with near-flat band weights.
  // These are not audio features; they exist only inside the renderer.
  const base=.324+.051*Math.sin(t*.66);
  const idleBands=Array.from({length:6},(_,i)=>base+.036*Math.sin(t*(.73+i*.11)+i*1.37));
  const mean=idleBands.reduce((sum,n)=>sum+n,0)/6;
  const idleBass=.88*(idleBands[0]+idleBands[1])/2;
  const idleEnergy=1.06*mean;
  return {weight:next,bass:bass+(1-next)*idleBass*(1-bass),energy:energy+(1-next)*idleEnergy*(1-energy)};
}
/* END VISUAL_ONLY_IDLE */
let visualAudioWeight=0;
const start=performance.now();
function tick(now){if(stopped)return;
  if(preview){const t=(now-start)/1000,mode=new URLSearchParams(location.search).get('level');const a=mode==='low'?.04:mode==='high'?.06:.05+.01*Math.sin(t*5);accept({playing:true,bands:[a,a*.85,a*.75,a*.55,a*.25,a*.2]})}
  const live=frame.playing && now-lastFeature<2200;const on=true;
  setMode(on);
  if(on){
    // LED values are intentionally low-amplitude, not a normalized FFT. Use a slowly decaying
    // peak reference and a noise gate, so realistic 2â€“6% values visibly drive the sphere.
    const dt=Math.min(.10,Math.max(.001,(now-(lastTick||now-16))/1000));lastTick=now;
    const bands=live?frame.bands:[0,0,0,0,0,0];const peak=Math.max(...bands),mean=bands.reduce((a,x)=>a+x,0)/6;
    peakRef=Math.max(.040,peak,peakRef*Math.exp(-dt/5));meanRef=Math.max(.020,mean,meanRef*Math.exp(-dt/5));
    const amplitude=peak<=.006?0:clamp((peak/peakRef-.20)/.80);
    const low=(bands[0]+bands[1])/2;
    const lowEmphasis=mean>.001?clamp(low/(mean*1.8)):0;
    let b=amplitude*(.78+.22*lowEmphasis),e=peak<=.006?0:clamp(.65*amplitude+.35*clamp((mean/meanRef-.20)/.80)),rawPeak=peak;
    if(live&&frame.visual){
      const rms=frame.visual.rms;
      visualRef=Math.max(.0005,rms*1.12,visualRef*Math.exp(-dt/5));
      const relative=rms<=.00005?0:clamp((rms/visualRef-.08)/.92);
      const lows=Number.isFinite(frame.visual.centroid)?1-frame.visual.centroid/5:.5;
      b=relative*(.78+.22*lows);e=relative;rawPeak=rms;
    }
    sBass+=(b-sBass)*(1-Math.exp(-dt/(b>sBass?.014:.075)));
    sEnergy+=(e-sEnergy)*(1-Math.exp(-dt/(e>sEnergy?.014:.075)));
    const elapsed=(now-start)/1000;
    const visual=idleVisual(elapsed,dt,sBass,sEnergy,visualAudioWeight);visualAudioWeight=visual.weight;
    uniforms.uBass.value=visual.bass;uniforms.uEnergy.value=visual.energy;uniforms.uTime.value=elapsed;
    surface.dataset.ambientWeight=(1-visualAudioWeight).toFixed(3);
    surface.dataset.renderDrive=visual.bass.toFixed(3);
    surface.dataset.rawPeak=rawPeak.toFixed(6);surface.dataset.drive=sBass.toFixed(3);
    composer.render();frameCount++;surface.dataset.frames=String(frameCount);if(onFrame)onFrame(frameCount,renderer.getContext(),canvas);
  }else{sBass=0;sEnergy=0;peakRef=.06;meanRef=.03;lastTick=0}
  raf=requestAnimationFrame(tick)
}
canvas.style.display='block';raf=requestAnimationFrame(tick);


return {accept,close(){
  if(stopped)return;
  stopped=true;cancelAnimationFrame(raf);observer.disconnect();
  // This mount owns the passes and its private canvas. EffectComposer
  // releases its two swap targets, but not the bloom or output passes.
  for(const pass of composer.passes)pass.dispose?.();
  geo.dispose();material.dispose();composer.dispose();renderer.dispose();
  renderer.forceContextLoss();
  canvas.remove();gallery.remove()
}};
}
