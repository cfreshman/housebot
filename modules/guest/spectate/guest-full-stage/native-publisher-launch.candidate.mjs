import {spawn} from 'node:child_process';
import {isAbsolute,dirname,delimiter} from 'node:path';
export function createNativePublisherLauncher({executable,dllDirs,origin,environment=process.env,spawnChild=spawn}){
 if(!isAbsolute(executable)||!Array.isArray(dllDirs)||!dllDirs.every(isAbsolute)||typeof origin!=='string')throw Error('explicit local deployment needed');
 return async ({origin:requested})=>{
  if(requested!==origin)throw Error('publisher destination refused');
  const child=spawnChild(executable,[],{cwd:dirname(executable),shell:false,windowsHide:true,stdio:['pipe','pipe','pipe'],env:{...environment,PATH:[...dllDirs,environment.PATH].filter(Boolean).join(delimiter),HOUSEBOT_OWNED_LIVEKIT_ORIGIN:origin}});
  let line='',exited=false;const lines=new Set(),ends=new Set();
  const finish=()=>{if(exited)return;exited=true;for(const f of ends)f()};
  child.on('error',finish);child.on('exit',finish);child.stdin.on('error',finish);
  child.stderr.resume(); // SDK stderr may include sensitive session identifiers; never log.
  child.stdout.setEncoding('utf8');child.stdout.on('data',text=>{
   line+=text;if(line.length>8192){child.kill();return}
   for(let i;(i=line.indexOf('\n'))>=0;){const s=line.slice(0,i).replace(/\r$/,'');line=line.slice(i+1);for(const f of lines)f(s)}
  });
  return {write:text=>{if(exited||child.stdin.destroyed||child.stdin.writableLength>16_000)throw Error('publisher pipe unavailable');if(!child.stdin.write(text))throw Error('publisher pipe backpressure')},onLine:f=>lines.add(f),onExit:f=>{ends.add(f);if(exited)queueMicrotask(f)},stop(){if(!exited)child.stdin.end('stop\n')},kill(){if(!exited)child.kill()},waitForExit:ms=>exited?Promise.resolve(true):new Promise(resolve=>{const f=()=>{clearTimeout(t);ends.delete(f);resolve(true)},t=setTimeout(()=>{ends.delete(f);resolve(false)},ms);ends.add(f)})};
 }
}
