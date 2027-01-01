// The dedicated generator uses the existing receiver's exclusive local engine lease.
const args=Object.fromEntries(process.argv.slice(2).filter(v=>v.startsWith('--')).map(v=>{const [k,...parts]=v.slice(2).split('=');return [k,parts.length?parts.join('='):true]}));
const action=args.action||(args['run-idle-approved']?'preview':'status');
if(!['status','preview','publish','resume','pause','cancel'].includes(action))throw Error('Use --action=status|preview|publish|resume|pause|cancel');
const request={op:'operator_kiosk2_generator',action};
if(typeof args.brief==='string')request.brief=args.brief;
if(typeof args['brief-file']==='string')request.brief=await (await import('node:fs/promises')).readFile(args['brief-file'],'utf8');
if(args.runId)request.runId=args.runId;
if(args.retryRunId)request.retryRunId=args.retryRunId;
if(args.startAt)request.startAt=Number(args.startAt);
if(args.everyMs)request.everyMs=Number(args.everyMs);
const base='http://127.0.0.1:3210/api/',ping=await fetch(base+'ping'),key=(await ping.json()).key;
if(!key)throw Error('Receiver not available.');
const response=await fetch(base+'bridge',{method:'POST',headers:{'Content-Type':'application/json','X-Orbit-Key':key},body:JSON.stringify(request)});
const result=await response.json();if(!response.ok)throw Error(result.error||'Generator request failed.');console.log(JSON.stringify(result,null,2));
