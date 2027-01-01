"""Measure lossless archive packetization against fixed blocked browser ACK slots.
No live targets. Reuse the archived PWA, encrypted lane, Chromium and exact current Box worker."""
from pathlib import Path
import hashlib,json,subprocess,os
r=Path(__file__).resolve().parent;u=r.parent/'realtime-audio-integration'
os.chdir(r)
s=(r/'browser-test.mjs').read_text()
def change(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
change("const file=paths.find(existsSync)","""if(n==='sensor-producers.mjs')paths.unshift(join(a,'sensor-v23',process.env.PACK,n))
 const file=paths.find(existsSync)""")
change("const start=Date.now();event('request-stall');write('stall',true)","""const start=Date.now();event('withhold-receipts')
 await src.evaluate(ms=>{window.delayUntil=Date.now()+ms},seconds*1000)""")
change("await until(()=>existsSync(join(state,'stalled')),'storage fault')","")
change("const a=await(await ready()).sendSampleOrdered(m,b,...rest)","""const begin=Date.now(),a=await(await ready()).sendSampleOrdered(m,b,...rest)
   if(begin<window.delayUntil)await new Promise(r=>setTimeout(r,Math.max(0,1450-(Date.now()-begin))))""")
change('Math.ceil(seconds*2)+8','Math.ceil(seconds*2)+12')
(r/'ack-pair.mjs').write_text(s)
v=(r/'verify-run.py').read_text()
v=v[:v.index(' stall=')]+""" stall=next(x['at']for x in read('events')if x['type']=='withhold-receipts')
"""+v[v.index(' snapshots='):]
(r/'verify-ack.py').write_text(v)
name='sensor-producers.mjs'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
m=json.loads((u/'sensor-v23/manifest.json').read_text())[name]
assert sha(u/'site/housebot/sensor'/name)==m['before']
for what,key in [('before','before'),('public','after')]:
 assert sha(u/'sensor-v23'/what/name)==m[key]
 for entry in json.loads((r/'RELEASE-LOCK.json').read_text())['files']:assert sha(Path(entry['destination']))==entry['candidate']
 run='ack1450-'+what+'-01'
 if not (r/'runs'/run/'summary.json').exists():
  with open(r/(run+'.log'),'x')as out:
   subprocess.run(['node','ack-pair.mjs','candidate',run,'21'],check=True,stdout=out,stderr=subprocess.STDOUT,env={**os.environ,'PACK':what},timeout=85)
 subprocess.run([os.sys.executable,'-B','verify-ack.py',run],check=True)

