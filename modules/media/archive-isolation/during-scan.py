from health import *
from collections import Counter
start=time.time();rows=[];seen=set()
while time.time()-start<float(sys.argv[1]):
 scan=[(d.get('phase'),d.get('bytes'),round(time.time()-f.stat().st_mtime,1))for f in (state/'room-captures').glob('**/session.json')if (d:=read(f)).get('bytes')]
 mic=read(O/'jarvis-mic-level.json');a=read(state/'browser-archive-health.json')
 ctl=read(state/'direct-audio-health.json');now=round(time.time()*1000)
 inputs={x['id'][:13]:[x['status'],(x.get('lastDiagnostic')or{}).get('ackLatencyMs'),(x.get('lastDiagnostic')or{}).get('pendingBatches')]for x in read(state/'browser-sensors.json').get('sources',[])if x.get('kind')=='microphone'}
 events=[]
 for x in ctl.get('history',[]):
  if x['at']/1000>=start and x['type']in ('answer','closed','audio-direct-stop') and (x['at'],x['type'])not in seen:
   seen.add((x['at'],x['type']));events.append([x['at'],x['type'],x['outcome']])
 rows.append([now,scan,inputs,a.get('pending'),a.get('oldestPendingMs'),(mic.get('activeInput')or{}).get('id','')[:13],(mic.get('speechGain')or{}).get('samples'),read(O/'jarvis-status.json').get('phase'),events])
 if scan and all(s[0]!='receiving'for s in scan):break
 time.sleep(1.25)
print(rows[-1]);print(Counter((x[5],x[6],x[7])for x in rows))
(R/sys.argv[2]).write_text(json.dumps(rows))

