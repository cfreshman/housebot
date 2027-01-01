import {spawn} from 'node:child_process';import {isAbsolute,dirname,delimiter} from 'node:path';
const clean=x=>typeof x==='string'&&x.length>0&&!/[\r\n\0]/.test(x);
export function createOwnerBrowserSdkReceiver({executable,dllDirs,origin,environment=process.env,spawnChild=spawn,clock=Date.now}){
 if(!isAbsolute(executable)||!dllDirs?.every(isAbsolute)||typeof origin!=='string'||!origin.startsWith('wss://'))throw Error('explicit owner core receiver deployment required');
 async function startReceiver(input){
  const {url,token,key,publisherIdentity,sourceId,sourceEpoch,epoch,requestedWidth,requestedHeight,requestedFrameRate}=input;
  if(url!==origin||![url,token,key,publisherIdentity,sourceId,sourceEpoch,epoch].every(clean))throw Error('invalid exact owner receiver binding');
  const child=spawnChild(executable,[],{cwd:dirname(executable),shell:false,windowsHide:true,stdio:['pipe','pipe','pipe'],env:{...environment,PATH:[...dllDirs,environment.PATH].filter(Boolean).join(delimiter),HOUSEBOT_OWNED_LIVEKIT_ORIGIN:origin}});
  const s={sourceId,sourceEpoch,epoch,child,closed:false,exited:false,receipt:null};let buffer='',prior=null,connected=false,resolveReady,rejectReady;
  const ready=new Promise((resolve,reject)=>{resolveReady=resolve;rejectReady=reject});
  const deadline=setTimeout(()=>rejectReady(Error('owner receiver connection unavailable')),9500);
  const end=()=>{s.exited=true;s.closed=true;if(!connected)rejectReady(Error('owner receiver exited'))};
  child.on('error',end);child.on('exit',end);child.stdin.on('error',end);child.stderr.resume();child.stdout.setEncoding('utf8');
  child.stdout.on('data',raw=>{
   buffer+=raw;if(buffer.length>8192){child.kill();return}
   for(let i;(i=buffer.indexOf('\n'))>=0;){const l=buffer.slice(0,i).replace(/\r$/,'');buffer=buffer.slice(i+1);
    if(l==='RECEIVER_READY'){connected=true;resolveReady(s);continue}
    if(l==='STOPPED'){s.closed=true;continue}
    const f=/^DECODED ([1-9][0-9]*) ([1-9][0-9]*) ([1-9][0-9]*) (h264|vp8|other) (-?[0-9]+)$/.exec(l);
    if(!f||s.closed)continue;
    const count=Number(f[1]),width=Number(f[2]),height=Number(f[3]),pts=Number(f[5]),at=clock();
    if(!Number.isSafeInteger(count)||!Number.isSafeInteger(pts)||width>4096||height>4096||prior&&count<=prior.count)continue;
    const sameSize=prior&&prior.width===width&&prior.height===height;
    const rate=sameSize&&pts>prior.pts?(count-prior.count)*1e6/(pts-prior.pts):null;
    const fullSize=width>=requestedWidth&&height>=requestedHeight||width>=requestedHeight&&height>=requestedWidth;
    const fullRate=Boolean(fullSize&&Number.isFinite(requestedFrameRate)&&requestedFrameRate>0&&Number.isFinite(rate)&&rate>=requestedFrameRate*.8);
    s.receipt={sourceId,sourceEpoch,epoch,e2ee:true,ready:true,framesDecoded:count,width,height,codec:f[4],observedAt:at,decodedFps:rate,fullRate};prior={count,width,height,pts};
   }
  });
  try{child.stdin.write([url,token,key,publisherIdentity,sourceId,sourceEpoch,epoch].join('\n')+'\n');await ready;return s}catch(e){await stopReceiver(s);throw e}finally{clearTimeout(deadline)}
 }
 async function stopReceiver(s){
  if(!s||s.exited)return;s.closed=true;try{s.child.stdin.end('stop\n')}catch{}
  await new Promise(resolve=>{if(s.exited)return resolve();const done=()=>{clearTimeout(timer);resolve()},timer=setTimeout(()=>{try{s.child.kill()}catch{};resolve()},750);s.child.once('exit',done)});
 }
 async function receiverReceipt(s){return s&&!s.closed&&s.receipt&&clock()-s.receipt.observedAt>=0&&clock()-s.receipt.observedAt<=5000?{...s.receipt}:null}
 return {startReceiver,stopReceiver,receiverReceipt};
}
