import net from 'node:net';
import {timingSafeEqual} from 'node:crypto';
const MAX_BYTES=192000,MAX_LINE=260000;
export const sharedAsrPipe=String.raw`\\.\pipe\housebot-intercom-shared-asr-v1`;
export function startSharedIntercomAsr({endpoint=sharedAsrPipe,token,available,recognize}){
 if(!/^[a-f0-9]{64}$/i.test(token)||typeof recognize!=='function')throw Error('Exact local capability required');
 let busy=false,closed=false;const sockets=new Set();
 const equal=x=>typeof x==='string'&&Buffer.byteLength(x)===Buffer.byteLength(token)&&timingSafeEqual(Buffer.from(x),Buffer.from(token));
 const server=net.createServer(s=>{sockets.add(s);s.setEncoding('utf8');let input='',running=false;const close=()=>{sockets.delete(s)};s.on('close',close);s.on('error',()=>{});s.setTimeout(28000,()=>s.destroy());
  s.on('data',async chunk=>{if(running)return s.destroy();input+=chunk;if(input.length>MAX_LINE)return s.destroy();const i=input.indexOf('\n');if(i<0)return;running=true;if(i!==input.length-1)return s.destroy();
   let pcm,owned=false;const send=(result)=>{if(!s.destroyed)s.end(JSON.stringify(result)+'\n')};
   try{const m=JSON.parse(input.slice(0,i));input='';if(!equal(m.token)||m.op!=='contextual-intercom-response'||typeof m.pcm!=='string'||m.pcm.length>256000||busy||!available())return send({ok:false});
    pcm=Buffer.from(m.pcm,'base64');m.pcm='';if(pcm.length<6400||pcm.length>MAX_BYTES||pcm.length%2)return send({ok:false});
    busy=owned=true;const active=()=>!closed&&!s.destroyed&&available();const text=await recognize(pcm,{active});if(!active())return;send({ok:true,text:String(text??'').slice(0,300)});
   }catch{send({ok:false})}finally{pcm?.fill(0);if(owned)busy=false}
  });
 });server.on('error',()=>{});
 return {listen:()=>new Promise((r,j)=>{server.once('error',j);server.listen(endpoint,r)}),close(){closed=true;for(const s of sockets)s.destroy();server.close()}};
}
export function recognizeSharedIntercom({endpoint=sharedAsrPipe,token,timeoutMs=25000},pcm,{active=()=>true}={}){
 if(!Buffer.isBuffer(pcm)||pcm.length<6400||pcm.length>MAX_BYTES||pcm.length%2||!active())return Promise.reject(Error('Bounded local response unavailable'));
 return new Promise((resolve,reject)=>{let buf='',done=false;const s=net.createConnection(endpoint);
  const finish=(error,text)=>{if(done)return;done=true;clearInterval(timer);s.destroy();error?reject(error):resolve(text)};
  const timer=setInterval(()=>{if(!active())finish(Error('Response ended'))},100);timer.unref?.();
  s.setTimeout(timeoutMs,()=>finish(Error('Local decoder unavailable')));s.on('error',()=>finish(Error('Local decoder unavailable')));s.on('close',()=>finish(Error('Local decoder closed')));
  s.setEncoding('utf8');s.on('connect',()=>s.write(JSON.stringify({op:'contextual-intercom-response',token,pcm:pcm.toString('base64')})+'\n'));s.on('data',chunk=>{buf+=chunk;if(buf.length>4096)return finish(Error('Unexpected response'));const i=buf.indexOf('\n');if(i>=0){try{const r=JSON.parse(buf.slice(0,i));if(r.ok!==true||typeof r.text!=='string')throw Error();finish(null,r.text)}catch{finish(Error('Local decoder unavailable'))}}});
 });
}
