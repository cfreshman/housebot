from health import *
import psutil
from statistics import median
cfg=read(O/'owner-paired-sensor-video-config.json');src=cfg['audioSourceIds'][0];start=time.time()
d=sqlite3.connect(Path(cfg['sourceDatabase']).as_uri()+'?mode=ro',uri=True,timeout=.3)
q="""SELECT json_extract(a.doc,'$.nextNative'),json_extract(a.doc,'$.rate'),json_extract(a.doc,'$.sequence'),substr(json_extract(a.doc,'$.epoch'),1,8),s.last FROM audio_checkpoint a join source s on a.source=s.id WHERE a.source=?"""
rows=[];psutil.cpu_percent()
while time.time()-start<float(sys.argv[1]):
 try:
  now=time.time()
  n,rate,seq,ep,ts=d.execute(q,(src,)).fetchone()
  w=read(state/'owner-preferred-audio-status.json');p=w['timing']['packets'][-1]
  h=read(state/'direct-audio-health.json');ar=read(state/'browser-archive-health.json')
  m=read(O/'jarvis-mic-level.json');gain=m.get('speechGain') or{};mic=read(O/'intercom-host-mic-status.json')
  x=[round(now*1000),n,rate,seq,ep,round(ts*1000),p[0][:8],p[1],p[2]+p[3],p[4],p[6],p[8],p[10],psutil.cpu_percent(),ar.get('pending'),ar.get('error'),ar.get('registryError'),(m.get('activeInput')or{}).get('id')==src,mic.get('id')==src,gain.get('gainEndDb'),gain.get('referenceGainCapDb'),m.get('failureAt'),h.get('decodedReceipts')]
  rows.append(x)
 except (KeyError,IndexError,sqlite3.Error):pass
 time.sleep(.44)
def stat(x):
 x=sorted(x)
 return [round(y,1) for y in [min(x),median(x),x[int(.95*len(x))],max(x)]]if x else []
b=dict(samples=len(rows),archiveSessions=len(set(x[4]for x in rows)),directSessions=len(set(x[6]for x in rows)),ageArchive=stat(x[0]-x[5]for x in rows),ageDirect=stat(x[0]-x[10]for x in rows),paired=stat((x[1]-x[8])*1e3/x[2]for x in rows if x[2]==x[9]and x[0]-x[10]<1500),selected=sum(x[17]for x in rows),both=sum(x[17]and x[18]for x in rows),hostLoad=stat(x[13]for x in rows),currentGain=stat(x[19]for x in rows if x[19]!=None),pending=stat(x[14]for x in rows if x[14]!=None))
print(b);(R/sys.argv[2]).write_text(json.dumps(dict(start=start,rows=rows,brief=b)))

