const MAX=90;
const valid=(x,max=10000)=>Number.isFinite(x)&&x>=0&&x<=max;
function summary(values){if(!values.length)return null;const a=values.slice().sort((a,b)=>a-b);return {n:a.length,p50:Math.round(a[Math.floor((a.length-1)*.5)]*10)/10,p95:Math.round(a[Math.floor((a.length-1)*.95)]*10)/10};}
export function createSurfaceLatencySampler(){
 const samples={captureToExpectedMs:[],captureToReceiveMs:[],receiveToExpectedMs:[],decodeMs:[]};let previous=null;
 function add(k,v){if(!valid(v))return;const q=samples[k];q.push(v);if(q.length>MAX)q.shift();}
 return {recordFrame(now,m){const display=m.expectedDisplayTime;
  if(Number.isFinite(display)&&Number.isFinite(m.captureTime))add('captureToExpectedMs',display-m.captureTime);
  if(Number.isFinite(m.captureTime)&&Number.isFinite(m.receiveTime))add('captureToReceiveMs',m.receiveTime-m.captureTime);
  if(Number.isFinite(display)&&Number.isFinite(m.receiveTime))add('receiveToExpectedMs',display-m.receiveTime);
  if(Number.isFinite(m.processingDuration))add('decodeMs',m.processingDuration*1000);
 },snapshot(inbound){const out={basis:'remote-rtp-clock-estimate',...Object.fromEntries(Object.entries(samples).map(([k,v])=>[k,summary(v)]))};
 const cur=inbound?{id:inbound.id,delay:inbound.jitterBufferDelay,minimum:inbound.jitterBufferMinimumDelay,emitted:inbound.jitterBufferEmittedCount,decoded:inbound.framesDecoded,decode:inbound.totalDecodeTime,discarded:inbound.framesDropped}:null;
 if(cur&&previous&&cur.id===previous.id){for(const [name,num,den] of [['windowJitterMs','delay','emitted'],['windowJitterMinimumMs','minimum','emitted'],['windowDecodeMs','decode','decoded']]){const n=cur[num]-previous[num],d=cur[den]-previous[den];if(d>0&&valid(n/d*1000))out[name]=Math.round(n/d*1000*10)/10;}const dropped=cur.discarded-previous.discarded;if(Number.isInteger(dropped)&&dropped>=0)out.windowDropped=dropped;}
 previous=cur;return out;}};
}