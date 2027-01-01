from health import *
from urllib.request import urlopen
from collections import Counter
u=R.parent/'realtime-audio-integration'
core=R.parent/'intercom-orderly-close-stage'
lock=read(core/'recording-release.json')
assert digest(core/'recording-release.json')=='bed6e1fa1cc595ca4fd1ec4834a0ebc0df20e234ee8129496bc70865cf4cf565'
delta=read(core/'independent-release.json')
assert digest(core/'independent-release.json')=='4fe9b732beaf5123dc829fb494c3943289ba3973767d005782a2b3637e5c0f55'
assert delta['base']==digest(core/'recording-release.json')
expected={x['path']:x['after'] for x in lock['local']}
for f in delta['local']:
 assert expected[f['path']]==f['before'] and digest(core/f['source'])==f['after']
 expected[f['path']]=f['after']
assert all(digest(Path(p))==h for p,h in expected.items())
assert all(digest(Path(f['destination']))==f['candidate'] for f in read(R/'RELEASE-LOCK.json')['files'])
old=read(R/'live-before.json')
for _ in range(16):
 s=sample()
 if s['journal']==(0,0,0) and s['archive']['status']=='current' and not s['pendingLast120']:break
 time.sleep(.4)
with urlopen('http://127.0.0.1:19924/v3/paths/get/'+read(state/'kiosk-surface.json')['path'],timeout=2)as f:
 x=json.load(f);s.update(readers=len(x['readers']),bytesSent=x['bytesSent'])
s['changedKnown']=[k for k,v in s['hashes'].items()if old['hashes'][k]!=v]
assert s['changedKnown']==['call-recording-controller.mjs']
cfg=read(O/'owner-paired-sensor-video-config.json');src=cfg['audioSourceIds'][0];start=read(R/'live-early.json')['publisher']['at']/1000
# First observed full mono epoch following the acknowledged targeted reload.
proof=read(R/'queue-proof-172.json')
loaded=proof['start']+next(x['first'] for x in proof['epochs'] if x['sizes'].get('31360') and x['first']>0)
assert loaded>read(R/'refresh-mic.json')['command']['createdAt']/1000
path=Path(cfg['sourceDatabase'])
with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)as d:
 s['uncommittedOlderThan10s']=d.execute('select count(*) from packet where t>=? and t<? and accepted=0',(start,time.time()-10)).fetchone()[0]
 for lo,hi,name in [(start,loaded,'beforeNewBrowser'),(loaded,time.time(),'afterNewBrowser')]:
  s[name]=d.execute("""select count(*),sum(case when json_extract(doc,'$.reason')='Audio transport backlog' and json_extract(doc,'$.pendingBatches')=24 then 1 else 0 end),sum(coalesce(json_extract(doc,'$.droppedFrames'),0)) from diagnostic where source=? and received>=? and received<? and json_extract(doc,'$.event')='transport-error'""",(src,lo,hi)).fetchone()
s.update(archiveStart=start,observedBrowserStart=loaded,coreDelta=digest(core/'independent-release.json'),coreLocal=len(lock['local']),archiveLock=digest(R/'RELEASE-LOCK.json'),coreLock=digest(core/'recording-release.json'),public=len(read(R/'effective-public.json')['expected']),box=read(u/'recovery/verified-local.json')['checked'])
(R/'effective-live.json').write_text(json.dumps(s,indent=2))
print({k:s[k]for k in ['archive','worker','journal','selected','host','direct','display','readers','uncommittedOlderThan10s','beforeNewBrowser','afterNewBrowser','box','coreLocal','public']})

