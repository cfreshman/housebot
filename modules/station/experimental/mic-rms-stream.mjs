import {createSocket} from 'node:dgram';
// Numeric-only same-PC microphone telemetry. No audio, file writes,
// additional recorder or remote route. The existing dashboard remains separate.
export function createMicRmsStream({port=18781,now=Date.now}={}){
 const clients=new Set(),points=[];let lastAt=0,ready=false
 const socket=createSocket('udp4')
 const send=(res,value)=>{if(!res.destroyed&&!res.writableEnded&&!res.writableNeedDrain)res.write('data: '+JSON.stringify(value)+'\n\n')}
 function prune(){const cutoff=now()-45000;while(points.length&&points[0].at<cutoff)points.shift()}
 function ingest(packet){
  const t=now(),incoming=Array.isArray(packet?.points)?packet.points:[]
  if(incoming.length!==2||typeof packet.recording!=='boolean')return 0
  if(incoming.some(p=>!Number.isSafeInteger(p?.at)||!Number.isFinite(p?.rms)||p.rms<0||p.rms>32768||p.at<t-45000||p.at>t+1000)||incoming[1].at-incoming[0].at!==40)return 0
  const accepted=[]
  for(const p of incoming){if(p.at<=lastAt)continue;lastAt=p.at;const point={at:p.at,rms:p.rms,recording:packet.recording};if(Number.isFinite(p.cleanRms)&&p.cleanRms>=0&&p.cleanRms<=32768&&['shadow','active'].includes(p.aecMode)){point.cleanRms=p.cleanRms;point.aecMode=p.aecMode}if(p===incoming[1])for(const k of ['wakeScore','wakeRawScore','wakeVAD','wakeThreshold'])if(typeof p[k]==='number'&&Number.isFinite(p[k])&&p[k]>=0&&p[k]<=1)point[k]=p[k];points.push(point);accepted.push(point)}
  prune()
  if(accepted.length)for(const res of clients)send(res,{kind:'samples',points:accepted})
  return accepted.length
 }
 socket.on('message',(buf,peer)=>{if(peer.address!=='127.0.0.1'||buf.length>1024)return;try{ingest(JSON.parse(buf.toString('utf8')))}catch{}})
 socket.on('error',()=>{ready=false})
 socket.on('listening',()=>{ready=true})
 socket.bind(port,'127.0.0.1');socket.unref()
 return {ingest,ready:()=>ready,address:()=>socket.address(),open(res){if(!ready){res.writeHead(503);res.end();return}res.writeHead(200,{'Content-Type':'text/event-stream; charset=utf-8','Cache-Control':'no-store','Connection':'keep-alive','X-Content-Type-Options':'nosniff'});res.flushHeaders();clients.add(res);res.on('close',()=>clients.delete(res));prune();send(res,{kind:'snapshot',points:[...points]})},close(){for(const c of clients)c.end();clients.clear();socket.close()}}
}
