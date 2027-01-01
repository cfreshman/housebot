from health import *
from urllib.request import urlopen
import collections
def check():
 with urlopen('http://127.0.0.1:18773/api/audio',timeout=3)as f:
  status=json.load(f)
 with urlopen('http://127.0.0.1:18773/api/housebot/mic-stream',timeout=3)as f:
  p=json.loads(next(l for l in f if l.startswith(b'data:'))[5:])['points']
 now=time.time()*1000
 levels=read(O/'jarvis-mic-level.json')
 mic=read(O/'intercom-host-mic-status.json')
 scan=[(s.get('phase'),s.get('bytes'),round(time.time()-f.stat().st_mtime,1))for f in (state/'room-captures').glob('**/session.json')if (s:=read(f)).get('bytes')]
 last=lambda k:next((round(now-x['at'])for x in reversed(p)if type(x.get(k))in (int,float)),None)
 return dict(at=round(now),phase=status.get('phase'),fresh=status.get('metricFresh'),points=len(p),rms=last('rms'),clean=last('cleanRms'),wake=last('wakeRawScore'),id=(levels.get('activeInput')or{}).get('id','')[:13],gain=(levels.get('speechGain')or{}).get('samples'),host=mic.get('id','')[:13],active=mic.get('uplink',{}).get('active'),scan=scan)
if __name__=='__main__':
 rows=[];t=time.time()
 while time.time()-t<float(sys.argv[1]):
  try:rows.append(check())
  except (StopIteration,TimeoutError,OSError,ValueError) as e:rows.append({'error':type(e).__name__})
  (R/sys.argv[2]).write_text(json.dumps(rows))
  time.sleep(2)
 print(collections.Counter((x.get('phase'),x.get('fresh'),x.get('id'),x.get('gain'))for x in rows))
 print(rows[-1])

