"""One managed display reload, bound to the already configured mic's owner."""
from health import *
from uuid import uuid4
cfg=read(O/'owner-paired-sensor-video-config.json')
src,=cfg['audioSourceIds']
stamp=R/'refresh-mic.json'
assert not stamp.exists()
db=Path(cfg['sourceDatabase']);t=time.time()
hot=db.parent/'by-source'/src/('sensor-%010d.sqlite'%int(t//3600))
with sqlite3.connect(hot.as_uri()+'?mode=ro',uri=True)as d:
 n=d.execute("select max(json_extract(meta,'$.sampleCount')) from sample where source=? and media='audio-native' and t>?",(src,t-65)).fetchone()[0]
if not n or n>13440:print('New batch size already visible or state unknown',n);sys.exit()
with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)as d:
 (target,),=d.execute("select s.id from source s join source m on m.ownerHash=s.ownerHash where m.id=? and m.kind='microphone' and s.kind='display'",(src,)).fetchall()
assert target.startswith('browser-3b88e') and src.startswith('browser-29c06')
p=state/'browser-device-reload-command.json';q=state/'browser-device-reload-receipt.json'
before=read(p);rec=read(q)
assert before['requestId']==rec['requestId'] and rec['phase']=='reconnected' and t*1000-before['createdAt']>120000
for _ in range(40):
 x=sample()
 assert x['call'] is False and x['publisher']['phase']=='connected'
 if x['journal']==(0,0,0) and x['archive']['status']=='current'and not x['archive']['error']:break
 time.sleep(.25)
else:raise RuntimeError('No current journal snapshot')
cmd=dict(sourceId=target,requestId=str(uuid4()),createdAt=int(time.time()*1000))
tmp=p.with_suffix('.'+cmd['requestId']+'.tmp')
stamp.write_text(json.dumps(dict(command=cmd,previous=rec,journal=x['journal'],selected=x['selected'])))
tmp.write_text(json.dumps(cmd));assert read(p)==before;os.replace(tmp,p)
for _ in range(35):
 time.sleep(.5);reply=read(q)
 if reply.get('requestId')==cmd['requestId'] and reply['phase']=='reconnected':break
if reply.get('requestId')==cmd['requestId']:print(reply['phase'],reply['receivedAt']-cmd['createdAt'])
else:print('pending')

