import{readFileSync}from'node:fs';import{join}from'node:path';
// A positive owner-issued paired pause receipt is the ONLY off evidence. Unknown,
// stale, disconnected, missing device or ordinary media failures remain visible.
export function createCameraOffReader({state,read=path=>JSON.parse(readFileSync(path,'utf8')),now=Date.now}){
 return ({op,resource})=>{if(op!=='camera.live.read'||!/^browser-[a-f0-9]{24}$/.test(resource||''))return false;
 try{const p=read(join(state,'browser-capture-pause-receipt.json'));
 if(p?.sourceId!==resource||typeof p.requestId!=='string'||!/^[a-f0-9-]{36}$/i.test(p.requestId)||p.phase!=='stopped'||p.tracksLive!==0||p.transportActive!==false||!Number.isFinite(p.receivedAt)||p.receivedAt>now()+1000)return false;
 const command=read(join(state,'browser-capture-pause-command.json'));if(command?.sourceId!==resource||command.requestId!==p.requestId||command.operation!=='pause'||!Number.isFinite(command.createdAt)||command.createdAt>p.receivedAt)return false;
 const registry=read(join(state,'browser-sensors.json'));const c=Array.isArray(registry?.sources)?registry.sources.find(x=>x.id===resource):null;if(!c||c.kind!=='camera')return false;
 const last=Date.parse(c.lastReceivedAt),encoded=Date.parse(c.encodedVideo?.observedAt);if(!Number.isFinite(last))return false;
 return Math.max(last,Number.isFinite(encoded)?encoded:-Infinity)<=p.receivedAt;
 }catch{return false}};
}
