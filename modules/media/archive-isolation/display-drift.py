from health import *
from statistics import median
from collections import defaultdict
o=R/'display-check';study=read(o/'result.json');t0=study['anchor'];cfg=read(O/'owner-paired-sensor-video-config.json');src=cfg['audioSourceIds'][0]
db=Path(cfg['sourceDatabase']);hot=db.parent/'by-source'/src/('sensor-%010d.sqlite'%int(t0//3600000))
with sqlite3.connect(hot.as_uri()+'?mode=ro',uri=True,timeout=2)as d:
 n=d.execute("""select t*1000,json_extract(meta,'$.sampleCount'),json_extract(meta,'$.captureClock.sampleTime'),json_extract(meta,'$.captureClock.browserMonotonicMs'),json_extract(meta,'$.sampleRate') from sample where source=? and media='audio-native' and t>=? and t<? order by t""",(src,t0/1000,t0/1000+85)).fetchall()
p=[x for l in (o/'measured.jsonl').read_text().splitlines()for x in json.loads(l)['packets']if x[9]!=None and x[10]!=None]
def stats(rows):
 bins=defaultdict(list)
 for t,x in rows:bins[int(t)].append(x)
 pts=[(k,median(v))for k,v in sorted(bins.items())]
 slopes=[(y-x)/(j-i)for i,x in pts for j,y in pts if j-i>=5]
 return dict(n=len(rows),delta3=round(median(x for k,x in pts[-3:])-median(x for k,x in pts[:3]),2),slope=round(median(slopes),3),binDeltas=[round(x-pts[0][1],1) for k,x in pts])
res={}
for key in ['before','black','after']:
 a,b=[study[key][k]for k in ('start','end')]
 def active(t):return t0+a*1000<=t<t0+b*1000
 ar=[((t-t0)/1000,tick-(s+count)/rate*1000)for t,count,s,tick,rate in n if active(t)]
 rtc=[((x[6]-t0)/1000,x[6]-(x[9]+x[10])/2-x[2]/x[4]*1000)for x in p if active(x[6])]
 res[key]=dict(archive=stats(ar),direct=stats(rtc))
 print(key,res[key])
(o/'clock-motion.json').write_text(json.dumps(res,indent=2))

