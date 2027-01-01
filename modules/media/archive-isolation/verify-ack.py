from pathlib import Path
import sys,json,sqlite3,hashlib,math,collections,time
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent/'question-loop-stage'))
import sensor_archive as archive
import numpy as np,audioop
def inspect(name):
 state=root/'runs'/name
 assert state.resolve().parent==root/'runs'
 read=lambda n:json.loads((state/(n+'.json')).read_text())
 cfg=read('synthetic-only')
 summary=read('summary')
 ack=read('ui')['replies']
 rows=read('archive');packets=read('packets')
 s=rows[0]['sourceId'];assert all(x['sourceId']==s for x in rows)
 with sqlite3.connect((state/'hot/browser-sensor-receipts.sqlite').as_uri()+'?mode=ro',uri=True) as db:
  data=db.execute('SELECT t,accepted FROM packet WHERE source=? ORDER BY t',(s,)).fetchall()
  pending=db.execute("SELECT COUNT(*) FROM browser_outbox").fetchone()[0] if cfg['variant']=='candidate' else None
 bodies=sorted(archive.archived(state,s,data[0][0]-3,data[-1][0]+3,'audio-native'),key=lambda x:x[0])
 converted=sorted(archive.archived(state,s,data[0][0]-3,data[-1][0]+3,'audio-window'),key=lambda x:x[0])
 def key(m):return m['epoch'],m['seq']
 expected={key(x):x for x in rows}
 found=set();frames=0;derivatives=[];rolling=b'';old=None;cv=None;next_emit=15600
 for t,m,b in bodies:
  c=m['captureClock'];k=(c['streamEpoch'],c['sequence'])
  assert k in expected and k not in found;found.add(k)
  x=expected[k]
  assert x['hash']==hashlib.sha256(b).hexdigest()==m['sha256']
  assert x['start']==c['sampleTime'] and len(b)==x['count']*x['ch']*4
  if not old or k[0]!=old['epoch']or old['seq']+1!=k[1] or x['start']!=old['start']+old['count']:
   cv=None;rolling=b'';next_emit=15600
  orig=np.frombuffer(b,dtype='<f4').reshape(x['count'],x['ch']).mean(axis=1)
  mono=(np.clip(orig,-1,32767/32768)*32768).astype('<i2')
  v,cv=audioop.ratecv(mono.tobytes(),2,1,x['rate'],16000,cv)
  rolling+=v
  while next_emit<=len(rolling)//2:
   derivatives.append(rolling[(next_emit-15600)*2:next_emit*2]);next_emit+=7680
  frames+=x['count'];old=x
 assert all((a['epoch'],a['seq']) in found for a in ack)
 assert derivatives==[x[2]for x in converted]
 stall=next(x['at']for x in read('events')if x['type']=='withhold-receipts')
 snapshots=read('snapshots')
 health=[a['health']for a in snapshots if a['health']]
 times=read('events')
 ui=read('ui')
 dstages=collections.Counter(a['status']for a in health)
 direct=[p for p in packets if stall<=p[0]<summary['endedAt']]
 span=direct[-1][0]-direct[0][0]if direct else 0
 holes=sum(1 for a,b in zip(direct,direct[1:]) if a[2]+a[3]!=b[2]or a[5]!=b[5]or b[1]!=a[1]+1)
 result=dict(run=name,acks=len(ack),confirmedNativePackets=len(found),matchedFrames=frames,derivedWindows=len(derivatives),
    beforeAckErrors=sum(not r.get('ok') for r in rows),pending=pending,uncommitted=sum(x[1]==0 for x in data),
    pendingPeak=max([a['pending']for a in health]or[0]),reported=dstages,rtcDuringCount=len(direct),rtcDuringSpanMs=span,
    gapCount=holes,wireEpochs=len(set(p[5]for p in direct)),sourceEpochs=summary['sourceEpochs'],wireStates=ui['net'],
    workerFailed=summary['hostClosed'],duringStops=sum(1 for e in times if e['type']=='receiver-closed' and stall<e['at']<summary['endedAt']),
    firstStop=next((e['at']-stall for e in times if e['type']=='receiver-closed' and e['at']>stall),None),
    firstTimeout=next((e['at']-stall for e in times if e['type']=='supervisor-archive' and e['at']>stall),None))
 if pending==0:assert len(found)==len(expected)==len(data) and all(x[1]==1 for x in data)
 print(json.dumps(result));(state/'verified.json').write_text(json.dumps(result,indent=2))
for name in sys.argv[1:]:inspect(name)


