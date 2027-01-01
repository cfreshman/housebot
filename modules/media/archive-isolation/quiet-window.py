from health import *
from collections import Counter
rows=[];start=time.time();last=None
while time.time()-start<float(sys.argv[2]):
 x=read(O/'jarvis-aec-status.json')
 if x.get('at')and x['at']!=last:
  try:
   h=read(T/'work/dot-linked-speakers/status.json')
   c=next(z for z in h['devices'] if z['id']=='rain-speaker')['actual']['clock']
   g=read(O/'jarvis-mic-level.json');t=time.time()*1e3
   z=dict(at=x['at'],observed=round(t-x['at'],2),hubAge=round(t-h['at'],2),mode=x['mode'],eligible=x['voiceInputEligible'],capture=x['captureTiming'],selected=(g.get('activeInput')or{}).get('id','')[:13],samples=(g.get('speechGain')or{}).get('samples'),phase=read(O/'jarvis-status.json').get('phase'))
   for k in ['rain:ch1','rain:ch2']:
    q=x['sources'][k]
    ref=h['at']+c['hub']+(q['referenceEndRainNs']/1e6-c['local'])/c['slope']-h['hubTimeMs']
    z[k]=dict(refRel=round(ref-x['at'],2),required=q['nativeCausalClockUncertaintyMs'],age=q['referenceAgeMs'],verified=q['referenceVerified'],peak=q['referenceLatestPeak'],nonzero=q['nonzeroFramesTotal'],mode=q['mode'],generation=q['referenceGeneration'],evidence=q.get('causalQuiet'))
   rows.append(z);last=x['at']
   (R/sys.argv[1]).write_text(json.dumps(rows))
  except (KeyError,TypeError,StopIteration):pass
 time.sleep(.18)
print(len(rows),Counter(x['mode']for x in rows))

