from health import *
import psutil
psutil.cpu_percent()

from collections import Counter
from statistics import median
target=read(O/'owner-paired-sensor-video-config.json')['audioSourceIds'][0]
start=time.time()*1000
rows=[];events={};packets={};blocks={}
while time.time()*1000-start<float(sys.argv[1])*1000:
 ar=read(state/'browser-archive-health.json');ctrl=read(state/'direct-audio-health.json')
 mic=read(O/'jarvis-mic-level.json');host=read(O/'intercom-host-mic-status.json')
 raw=read(state/'owner-preferred-audio-status.json');x=raw.get('sources',{}).get(target,{})
 timing=raw.get('timing',{});t=time.time()*1000
 for p in timing.get('packets',[]):
  if p[8]>=start:packets[p[0],p[1]]=p
 for b in timing.get('blocks',[]):
  if b[3]>=start:blocks[b[0],b[2]]=b
 for e in ctrl.get('history',[]):
  if e['at']>=start:events[e['at'],e['type']]=[e['at'],e['type'],e['outcome'],e.get('ms')]
 sel=mic.get('activeInput')or{}
 rows.append([round(t-start),sel.get('id')==target,host.get('id')==target,round(t-x['at']) if x.get('at') else None,ctrl.get('decodedReceipts'),ar.get('pending'),ar.get('registryFailures'),round(t-ar['at'])if ar.get('at')else None,round(t-mic['at'])if mic.get('at')else None,ar.get('failures'),ar.get('status'),ctrl.get('maxTimerIntervalMs'),psutil.cpu_percent(),round(psutil.virtual_memory().available/1e9,2),ctrl.get('at'),ar.get('error'),ar.get('registryError')])
 time.sleep(.38)
def s(a):
 v=sorted(x for x in a if type(x)in(int,float))
 return [round(x,1)for x in (median(v),v[int(.95*len(v))],max(v))]if v else []
p=list(packets.values());b=list(blocks.values());span=(time.time()*1000-start)/1000
brief=dict(cpu=s(x[12] for x in rows),s=round(span,1),samples=len(rows),selected=sum(x[1] for x in rows),agree=sum(x[1] and x[2]for x in rows),fresh=s(x[3]for x in rows),archivePending=s(x[5] for x in rows),archiveAge=s(x[7] for x in rows),micAge=s(x[8] for x in rows),events=dict(Counter(x[1]+'-'+x[2] for x in events.values())),packets=len(p),epochs=len(set(x[0]for x in p)),between=s(v[6]-u[6]for u,v in zip(p,p[1:]) if u[0]==v[0]),ipc=s(x[8]-x[6]for x in p),bound=s(x[10]for x in p),bounded=sum(x[10]!=None for x in p),blocks=len(b),modes=dict(Counter(x[9] for x in b)),coverage=dict(Counter(x[10]for x in b)),ready=s(x[6] for x in b),full=sum(x[10]=='complete' and x[6]!=None for x in b))
(R/sys.argv[2]).write_text(json.dumps(dict(start=start,rows=rows,events=list(events.values()),packets=p,blocks=b,brief=brief)))
print(json.dumps(brief))

