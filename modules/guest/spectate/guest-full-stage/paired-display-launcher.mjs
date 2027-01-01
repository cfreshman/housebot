/** Existing owner supervisor child contract, implemented by the paired browser
 * display delegation rather than a local FFmpeg/RTSP publisher. */
export function createPairedDisplayLauncher({bridge,clock=Date.now}){
 async function launch(input){
  const {binding:b,epoch,room,publisherIdentity,publisherToken,key,ttlMs,deadlineWall}=input;if(b.transport!=='paired-browser-direct'||typeof room!=='string'||typeof publisherIdentity!=='string')throw Error('Exact paired display grant required');
  const m={sourceId:b.sourceId,sourceEpoch:b.sourceEpoch,op:b.op,layer:b.layer,width:b.width,height:b.height,codec:b.codec,epoch,room,publisherIdentity,publisherToken,key:Buffer.from(key).toString('utf8'),ttlMs,deadlineWall};
  const offered=await bridge.offer(m);if(!offered?.accepted||offered.epoch!==epoch)throw Error('Paired display offer unavailable');m.key=null;m.publisherToken=null;
  let closed=false,exited=false,busy=false,renewing=false,latestLease=null,lastFrames=0,line=()=>{},exit=()=>{},timer;
  const exact={sourceId:b.sourceId,sourceEpoch:b.sourceEpoch,epoch};
  async function stop(){if(closed)return;closed=true;clearInterval(timer);try{await bridge.stop(exact)}catch{}exited=true;exit()}
  async function poll(){if(closed||busy)return;busy=true;try{const r=await bridge.status(exact);if(closed)return;if(!r?.active){line('STOPPED');return}const x=r.receipt;if(x&&Number.isSafeInteger(x.frames)&&x.frames>lastFrames&&Number.isSafeInteger(x.bytes)&&x.bytes>0){lastFrames=x.frames;line(`PUBLISHED ${x.frames} ${x.bytes} ${x.frames} 0`)}}catch(e){if(e?.authorityDenied)line('STOPPED')}finally{busy=false}}
  async function drain(){if(renewing||closed)return;renewing=true;try{while(latestLease&&!closed){const x=latestLease;latestLease=null;const r=await bridge.renew({...exact,...x});if(!r?.allowed){line('STOPPED');return}}}catch(e){if(e?.authorityDenied)line('STOPPED')}finally{renewing=false}}
  timer=setInterval(()=>void poll(),250);return{onLine(fn){line=fn;void poll()},onExit(fn){exit=fn},write(){/* initial native payload deliberately not interpreted */},renewLease(ttlMs,deadlineWall){if(closed)return;latestLease={ttlMs,deadlineWall};void drain()},stop(){void stop()},kill(){void stop()},async waitForExit(ms){const until=clock()+ms;while(!exited&&clock()<until)await new Promise(r=>setTimeout(r,30));return exited}};
 }
 return{launch};
}
