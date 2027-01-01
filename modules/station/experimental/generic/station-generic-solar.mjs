import {currentStationSummary} from './station-generic-summary.mjs';
// Extracted existing Station procedural Sun renderer. No personalized services.
const stationSuspended=()=>document.documentElement.dataset.crtSuspended==='true';
/* BEGIN SHARED SOLAR RENDERER */
const SOLAR_HUE_TIME_SCALE=1; // Temporary visual review can use 100; texture clock is separate.

function createSolarHueWander(seed=(Math.random()*4294967296)>>>0,{meanWait=240,transitionScale=1,onJump=null}={}){

 let rng=seed>>>0;

 const random=()=>{rng=(Math.imul(rng,1664525)+1013904223)>>>0;return (rng+.5)/4294967296};

 const wait=()=>-Math.log1p(-random())*meanWait;

 const speed=()=>(random()*2-1)*.045,duration=()=>26+18*random();

 const quickEase=x=>x*x*x*(x*(x*6-15)+10);

 const wrap=x=>Math.atan2(Math.sin(x),Math.cos(x));

 let azimuth=0,driftStart=0,v0=0,v1=speed(),span=duration(),nextEvent=wait(),jump=null;

 function driftAt(t){

  while(t>=driftStart+span){azimuth=wrap(azimuth+span*(v0+v1)*.5);driftStart+=span;v0=v1;v1=speed();span=duration()}

  const x=Math.max(0,Math.min(1,(t-driftStart)/span));

  // Exact integral of smoothstep-interpolated signed velocity, no tether.

  return azimuth+span*(v0*x+(v1-v0)*(x*x*x-.5*x*x*x*x));

 }

 return seconds=>{

  const t=Math.max(0,seconds);

  for(;;){

   if(jump){

    if(t<jump.end)return jump.from+(jump.to-jump.from)*quickEase(Math.max(0,(t-jump.start)/(jump.end-jump.start)));

    azimuth=wrap(jump.to);driftStart=jump.end;v0=0;v1=speed();span=duration();

    nextEvent=jump.end+wait();jump=null;

   }else if(t<nextEvent)return driftAt(t);

   else{

    const from=driftAt(nextEvent),direction=random()<.5?-1:1;

    const delta=direction*(Math.PI/2+random()*Math.PI/2);

    jump={start:nextEvent,end:nextEvent+(2+random())*transitionScale,from,to:from+delta};

    if(onJump)onJump({...jump});

   }

  }

 };

}

const solarBasePalette=[[.12,.011,.002],[.85,.095,.008],[1.,.43,.026],[1.,.88,.42]];

function solarRgbToLab(rgb){

 const [r,g,b]=rgb.map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);

 const l=Math.cbrt(.4122214708*r+.5363325363*g+.0514459929*b),

       m=Math.cbrt(.2119034982*r+.6806995451*g+.1073969566*b),

       n=Math.cbrt(.0883024619*r+.2817188376*g+.6299787005*b);

 return [.2104542553*l+.793617785*m-.0040720468*n,1.9779984951*l-2.428592205*m+.4505937099*n,.0259040371*l+.7827717662*m-.808675766*n];

}

function solarLabToLinear(L,a,b){

 const l=(L+.3963377774*a+.2158037573*b)**3,

       m=(L-.1055613458*a-.0638541728*b)**3,

       n=(L-.0894841775*a-1.291485548*b)**3;

 return [4.0767416621*l-3.3077115913*m+.2309699292*n,-1.2684380046*l+2.6097574011*m-.3413193965*n,-.0041960863*l-.7034186147*m+1.707614701*n];

}

function solarMaxChroma(L,x,y){

 let low=0,high=.5;

 for(let i=0;i<15;i++){

  const c=(low+high)*.5;

  if(solarLabToLinear(L,x*c,y*c).every(v=>v>=0&&v<=1))low=c;else high=c;

 }

 return low;

}

function createSolarPalette(){

 const info=solarBasePalette.map(rgb=>{

  const [L,a,b]=solarRgbToLab(rgb),C=Math.hypot(a,b),x=a/C,y=b/C;

  return {L,x,y,relative:Math.min(1,C/solarMaxChroma(L,x,y))};

 });

 const result=new Float32Array(12);

 const encode=v=>{const x=Math.min(1,Math.max(0,v));return x<=.0031308?12.92*x:1.055*x**(1/2.4)-.055};

 return angle=>{

  if(Math.abs(angle)<1e-10){result.set(solarBasePalette.flat());return result}

  const cs=Math.cos(angle),sn=Math.sin(angle);

  for(let i=0;i<4;i++){

   const p=info[i],x=p.x*cs-p.y*sn,y=p.x*sn+p.y*cs;

   // Fixed perceptual lightness and same proportion of available sRGB chroma

   // preserve punch without clipping hues that have a narrower gamut.

   const C=p.relative*solarMaxChroma(p.L,x,y),rgb=solarLabToLinear(p.L,x*C,y*C).map(encode);

   result.set(rgb,i*3);

  }

  return result;

 };

}

 const vs='attribute vec2 position;void main(){gl_Position=vec4(position,0.,1.);}';

 const fs=`precision highp float;

 uniform vec2 res;uniform float time;uniform vec3 palette[4];

 float hash(vec2 q){vec3 p=fract(vec3(q.xyx)*.1031);p+=dot(p,p.yzx+33.33);return fract((p.x+p.y)*p.z);}

 float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1.,0.)),f.x),mix(hash(i+vec2(0.,1.)),hash(i+vec2(1.)),f.x),f.y);}

 float fbm(vec2 p){float v=0.,a=.52;mat2 rot=mat2(.86,.51,-.51,.86);for(int k=0;k<5;k++){v+=a*noise(p);p=rot*p*2.03+vec2(11.7,9.2);a*=.51;}return v;}

 void main(){

 vec2 xy=(gl_FragCoord.xy-.5*res)/res.x;vec2 disk=xy*.66;

 float t=time*.0672;vec2 p=xy*13.0+vec2(t*.14,-t*.08);

 vec2 flow=vec2(fbm(p*.72+vec2(t*.12,4.)),fbm(p*.77+vec2(7.,-t*.14)));

 vec2 q=p+3.2*(flow-.5);

 vec2 whorl=vec2(fbm(q*1.47+vec2(t*.08,8.)),fbm(q*1.55+vec2(16.,-t*.10)));

 vec2 f=q+3.2*(whorl-.5);

 float broad=fbm(f*.62+vec2(t*.035,0.));

 float fil=1.-abs(2.*noise(f*3.2+t*.03)-1.);

 float fine=fbm(f*6.0+vec2(t*.06,t*.04));

 float strands=pow(clamp(fil,0.,1.),5.)*.15;

 float density=clamp(.21+broad*.62+strands+(fine-.5)*.27,0.,1.);

 vec3 dark=palette[0],red=palette[1],orange=palette[2],hot=palette[3];

 vec3 color=mix(dark,red,smoothstep(.18,.55,density));color=mix(color,orange,smoothstep(.47,.74,density));color=mix(color,hot,smoothstep(.76,.92,density));

 color*=1.-.10*dot(disk,disk);gl_FragColor=vec4(color,1.);

 }`;

// Shared Station and mobile lifecycle. WebGL objects must be rebuilt after context restoration.
function normalizeSolarTheme(value){
 if(!value||!['fluctuating','sun','custom'].includes(value.mode))return null;
 if(value.mode==='custom'&&(!Number.isFinite(value.hue)||value.hue<0||value.hue>360))return null;
 return {mode:value.mode,hue:value.mode==='custom'?Math.round(value.hue):null};
}
function solarThemeAngle(theme,wanderAngle){
 const value=normalizeSolarTheme(theme);if(!value||value.mode==='fluctuating')return wanderAngle;
 if(value.mode==='sun')return 0;
 const [,a,b]=solarRgbToLab(solarBasePalette[1]);return value.hue*Math.PI/180-Math.atan2(b,a);
}

function createSolarRenderer(c,{active=()=>true,onFallback=()=>{},onReady=()=>{},theme=()=>null}={}){
 let gl,pr,buf,vsObj,fsObj,raf=0,last=-1000,solarStart=null,stopped=false,contextReady=false,needsReady=true,ut,up;
 const wander=createSolarHueWander(undefined,{transitionScale:Math.max(1,SOLAR_HUE_TIME_SCALE*.15)}),palette=createSolarPalette();
 const cancel=()=>{cancelAnimationFrame(raf);raf=0};
 const usable=()=>!stopped&&active()&&!document.hidden&&contextReady&&gl&&!gl.isContextLost();
 const fallback=()=>{if(stopped)return;contextReady=false;cancel();onFallback()};
 const compile=(kind,src)=>{const s=gl.createShader(kind);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error('Solar shader failed');return s};
 const resize=()=>{if(!contextReady||stopped||!gl||gl.isContextLost())return;const w=Math.min(960,innerWidth);c.width=w;c.height=Math.round(w*innerHeight/innerWidth);gl.viewport(0,0,c.width,c.height);gl.uniform2f(gl.getUniformLocation(pr,'res'),c.width,c.height)};
 function frame(ms){raf=0;if(!usable())return;raf=requestAnimationFrame(frame);if(ms-last<100)return;last=ms;if(solarStart===null)solarStart=ms;gl.uniform1f(ut,ms/1000);gl.uniform3fv(up,palette(solarThemeAngle(theme(),wander((ms-solarStart)/1000*SOLAR_HUE_TIME_SCALE))));gl.drawArrays(gl.TRIANGLE_STRIP,0,4);if(needsReady){needsReady=false;onReady()}}
 function sync(){if(!usable()){cancel();return}if(!raf)raf=requestAnimationFrame(frame)}
 function init(){if(stopped)return;cancel();contextReady=false;try{gl=c.getContext('webgl',{alpha:false,depth:false,antialias:false,powerPreference:'low-power'});if(!gl||gl.isContextLost()){fallback();return}
  pr=gl.createProgram();vsObj=compile(gl.VERTEX_SHADER,vs);fsObj=compile(gl.FRAGMENT_SHADER,fs);gl.attachShader(pr,vsObj);gl.attachShader(pr,fsObj);gl.linkProgram(pr);if(!gl.getProgramParameter(pr,gl.LINK_STATUS))throw Error('Solar shader failed');gl.useProgram(pr);buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),gl.STATIC_DRAW);const a=gl.getAttribLocation(pr,'position');gl.enableVertexAttribArray(a);gl.vertexAttribPointer(a,2,gl.FLOAT,false,0,0);ut=gl.getUniformLocation(pr,'time');up=gl.getUniformLocation(pr,'palette[0]');contextReady=true;needsReady=true;resize();sync()
 }catch{fallback()}}
 const lost=e=>{e.preventDefault();fallback()},restored=()=>init();c.addEventListener('webglcontextlost',lost);c.addEventListener('webglcontextrestored',restored);addEventListener('resize',resize,{passive:true});document.addEventListener('visibilitychange',sync);init();
 return {sync,close(){if(stopped)return;stopped=true;cancel();c.removeEventListener('webglcontextlost',lost);c.removeEventListener('webglcontextrestored',restored);removeEventListener('resize',resize);document.removeEventListener('visibilitychange',sync);if(gl&&!gl.isContextLost())try{if(buf)gl.deleteBuffer(buf);if(pr)gl.deleteProgram(pr);if(vsObj)gl.deleteShader(vsObj);if(fsObj)gl.deleteShader(fsObj);gl.getExtension('WEBGL_lose_context')?.loseContext()}catch{}}}
}
/* END SHARED SOLAR RENDERER */
let selectedSolarTheme={mode:'fluctuating',hue:null};
(function installSolarSim(){
 if(document.body.dataset.stationSolarSim!=='true')return;
 const c=document.createElement('canvas');c.id='solar-sim';c.setAttribute('aria-hidden','true');document.body.prepend(c);
 const renderer=createSolarRenderer(c,{active:()=>!stationSuspended(),theme:()=>selectedSolarTheme,onFallback(){c.hidden=true;document.body.dataset.stationSolarSim='false';document.body.dataset.stationSun='true'},onReady(){c.hidden=false;document.body.dataset.stationSolarSim='true';delete document.body.dataset.stationSun}});
 document.addEventListener('station-display-power',renderer.sync);
})();

(function mountSolarThemeSettings(){
 const control=document.getElementById('station-color-mode'),slider=document.getElementById('station-color-hue'),row=document.getElementById('station-color-custom'),status=document.getElementById('station-color-status'),swatch=document.getElementById('station-color-swatch');
 if(!control||!slider||!row||!status||!swatch)return;
 let saved={mode:'fluctuating',hue:null},queue=Promise.resolve(),seq=0,editing=false,loaded=false;
 function show(value){selectedSolarTheme=value;document.body.toggleAttribute('data-station-theme-custom',value.mode==='custom');document.body.style.setProperty('--station-theme-fallback-angle',(solarThemeAngle(value,0)*180/Math.PI)+'deg');control.value=value.mode;row.hidden=value.mode!=='custom';if(value.hue!==null)slider.value=String(value.hue);swatch.style.background=value.mode==='custom'?'hsl('+slider.value+' 70% 55%)':value.mode==='sun'?'#FA8619':'linear-gradient(90deg,#FA8619,#E84F8E,#7655D0)';status.textContent='';}
 function proposed(){return normalizeSolarTheme({mode:control.value,hue:Number(slider.value)});}
 function receive(value){const x=normalizeSolarTheme(value);if(x&&!editing){saved=x;show(x);loaded=true;control.disabled=false;slider.disabled=false}else if(!loaded)status.textContent='Color setting unavailable';}
 function commit(){const value=proposed();if(!value||!loaded)return;const n=++seq;editing=true;show(value);queue=queue.catch(()=>{}).then(async()=>{try{const response=await fetch('/api/station-theme',{method:'POST',headers:{'Content-Type':'application/json','X-Station-Theme':'1'},body:JSON.stringify(value)});if(!response.ok)throw Error();const result=normalizeSolarTheme(await response.json());if(!result)throw Error();saved=result;if(n===seq){editing=false;show(result)}}catch{if(n===seq){editing=false;show(saved);status.textContent='Color not saved. Try again.'}}});}
 control.addEventListener('change',commit);slider.addEventListener('input',()=>{const value=proposed();if(value){editing=true;show(value)}});slider.addEventListener('change',commit);
 control.disabled=true;slider.disabled=true;document.addEventListener('station-theme-summary',e=>receive(e.detail));receive(currentStationSummary()?.theme);
})();
