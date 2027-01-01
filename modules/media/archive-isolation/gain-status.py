from health import *
from collections import Counter
import itertools
src=read(O/'owner-paired-sensor-video-config.json')['audioSourceIds'][0]
t=time.time();rows=[]
while time.time()-t<float(sys.argv[1]):
 v=read(O/'jarvis-mic-level.json');h=read(O/'intercom-host-mic-status.json');pc=read(O/'jarvis-aec-status.json')
 x=read(state/'owner-preferred-audio-status.json').get('sources',{}).get(src,{})
 q=x.get('quality',{});g=v.get('speechGain')or{};s=(v.get('activeInput')or{}).get('id')
 now=round(time.time()*1000)
 coverage=lambda a:a.get('mode')=='cancelled'and a.get('referenceCoverage')=='complete' and a.get('groupReferenceCoverage')=='complete'
 ok=s==src;agree=ok and h.get('id')==src and g.get('samples')==1280;full=agree and coverage(q)
 rows.append([now,ok,agree,full,s=='pc-mic' and coverage(pc),coverage(pc),g.get('gainEndDb'),g.get('referenceGainCapDb'),g.get('referencePlaybackProtected'),g.get('samples'),q.get('mode'),q.get('unavailableSources'),now-x.get('at',0),q.get('rtcEpoch','')[:8],q.get('captureGeneration'),v.get('failureAt'),now-v.get('at',0),now-h.get('at',0),q.get('activePhysicalGroupRenderers'),h.get('uplink',{}).get('active')])
 time.sleep(.32)
def longest(i):
 good=[list(v) for k,v in itertools.groupby(rows,lambda x:x[i])if k]
 return max([round((x[-1][0]-x[0][0])/1000,2)for x in good]or[0])
out=dict(n=len(rows),span=round((rows[-1][0]-rows[0][0])/1000,2),preferred=sum(x[1] for x in rows),gainIntercom=sum(x[2] for x in rows),full=sum(x[3] for x in rows),longestMatch=longest(2),longestFull=longest(3),fallbackFull=sum(x[4] for x in rows),pcFull=sum(x[5] for x in rows),positiveGain=sum((x[6]or 0)>0 for x in rows),preferredGain=sum(x[1] and (x[6]or 0)>0 for x in rows),peakAppliedDb=max((x[6]or 0)for x in rows),epochs=len(set(x[13]for x in rows)),generations=len(set(x[14]for x in rows)),unavailable=Counter(k for x in rows for k in x[11]or[]),linked=Counter(k for x in rows for k in x[18]or[]),call=any(x[19] for x in rows))
print(out);(R/sys.argv[2]).write_text(json.dumps(dict(rows=rows,summary=out)))
