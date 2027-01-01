from health import *
from statistics import median
from collections import Counter
o=R/'display-check'
data=[json.loads(x) for x in (o/'measured.jsonl').read_text().splitlines() if x.endswith('}')]
marks={x['mark']:x['markAt']for x in data if x['markAt'] and x['mark']}
offsets=[t-int(m.split('-')[3])for m,t in marks.items()]
t0=median(offsets)
def s(v):
 a=sorted(x for x in v if isinstance(x,(int,float)))
 return [len(a),*[round(z,2) for z in [median(a),a[int(.95*len(a))],max(a)]]] if a else []
cfg=read(O/'owner-paired-sensor-video-config.json');src=cfg['audioSourceIds'][0];db=Path(cfg['sourceDatabase'])
with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=2)as d:
 diag=d.execute("""select received*1000,json_extract(doc,'$.event'),json_extract(doc,'$.ackLatencyMs'),json_extract(doc,'$.pendingBatches'),json_extract(doc,'$.droppedFrames'),json_extract(doc,'$.gapFrames') from diagnostic where kind='microphone' and source=? and received>=? and received<? order by received""",(src,t0/1000,t0/1000+85)).fetchall()
hot=db.parent/'by-source'/src/('sensor-%010d.sqlite'%int(t0//3600000))
with sqlite3.connect(hot.as_uri()+'?mode=ro',uri=True,timeout=2)as d:
 native=d.execute("""select t*1000,json_extract(meta,'$.sampleCount'),json_extract(meta,'$.captureClock.sampleTime'),substr(json_extract(meta,'$.captureClock.streamEpoch'),1,8),json_extract(meta,'$.captureClock.sequence') from sample where source=? and media='audio-native' and t>=? and t<? order by t""",(src,t0/1000,t0/1000+85)).fetchall()
ps=[v for x in data for v in x['packets']]
bs=[v for x in data for v in x['blocks']]
def slice(a,b,label):
 ok=lambda t:t0+1000*a<=t<t0+1000*b
 window=[x for x in data if ok(x['at'])]
 p=[x for x in ps if ok(x[6])]
 r=[x for x in bs if ok(x[3])]
 d=[x for x in diag if ok(x[0])]
 n=[x for x in native if ok(x[0])]
 pos=[x for x in window if x['screen'][1]=='rendered' and x['screen'][0]>=t0+a*1000]
 return dict(start=a,end=b,polls=len(window),n=len(p),directSeconds=round(sum(x[3]/x[4] for x in p),3),epochCount=len(set(x[0]for x in p)),breaks=sum(x[0]!=y[0]or x[2]+x[3]!=y[2]or x[1]+1!=y[1]for x,y in zip(p,p[1:])),arrival=s(y[6]-x[6]for x,y in zip(p,p[1:])),upper=s(x[10]for x in p),ipc=s(x[8]-x[6]for x in p),aec=s(x[6]for x in r),full=sum(x[10]=='complete' and x[6]!=None for x in r),blocks=len(r),agreement=sum(x['selected']and x['host']and x['gain']==1280 for x in window),ack=s(x[2]for x in d),diagnostics=dict(Counter(x[1]for x in d)),maxPending=max([x[3]or 0 for x in d]or[None]),archiveFrames=sum(x[1]for x in n),archiveBatches=len(n),archiveBreaks=sum(x[3]!=y[3]or x[2]+x[1]!=y[2] or x[4]+1!=y[4]for x,y in zip(n,n[1:])),dropped=max([x[4] or 0 for x in d]or[None]),reportedInputGap=max([x[5] or 0 for x in d]or[None]),cpu=s(x['cpu']for x in window),screen=s(x['screen'][4] for x in pos),visible=len(pos),markers=[k for k,t in marks.items() if ok(t)],archiveEpochs=len(set(x[3]for x in n)))
z=dict(anchor=t0,jitter=s(x-t0 for x in offsets),marks=marks,before=slice(8,28,'before'),black=slice(32,52,'black'),after=slice(58,78,'after'),all=slice(8,78,'all'))
for key in ['before','black','after','all']:
 print(key,{k:v for k,v in z[key].items()if k not in ('markers','diagnostics')})
if data[-1]['at']-t0>=78000:(o/'result.json').write_text(json.dumps(z,indent=2))

