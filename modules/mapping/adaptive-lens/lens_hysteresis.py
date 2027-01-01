"""User policy: 30 continuous seconds tighter, 1 second wider, exact stable target."""
import datetime as dt
class Hysteresis:
 def __init__(self,narrow_seconds=30.,wide_seconds=1.):self.narrow_seconds=narrow_seconds;self.wide_seconds=wide_seconds;self.by={}
 def tick(self,source,current,target,rank,now,valid,wall=None):
  # Unknown/missing or no change resets. Exact target change resets in either direction.
  if not valid or target not in rank or current not in rank or target==current:
   self.by.pop(source,None);return current,{'candidateRequestedMode':None,'candidateDirection':None,'eligibleSince':None,'candidateElapsedMs':0,'candidateRequiredMs':None,'candidateConditionTrue':False,'eligible':False}
  direction='narrowing' if rank[target]>rank[current] else 'widening';required=self.narrow_seconds if direction=='narrowing' else self.wide_seconds
  old=self.by.get(source)
  if not old or old['current']!=current or old['target']!=target or now-old['last']>1.5:
   old={'current':current,'target':target,'first':now,'wall':wall or dt.datetime.now(dt.timezone.utc).isoformat(),'last':now};self.by[source]=old
  old['last']=now;elapsed=max(0.,now-old['first']);ok=elapsed>=required
  return target if ok else current,{'candidateRequestedMode':target,'candidateDirection':direction,'eligibleSince':old['wall'],'candidateElapsedMs':round(elapsed*1000),'candidateRequiredMs':round(required*1000),'candidateConditionTrue':True,'eligible':bool(ok)}
if __name__=='__main__':
 h=Hysteresis();r={'3':0,'0':1,'4':2,'2':3};f=lambda c,t,now,v=True:h.tick('camera',c,t,r,now,v)[0]
 for i in range(60):assert f('3','4',i*.5)=='3'
 assert f('3','4',30.)=='4' # cannot tighten at 29.5s
 assert f('4','3',30.1)=='4' and f('4','3',30.6)=='4' and f('4','3',31.11)=='3'
 assert f('3','3',31.2)=='3'
 for i in range(20):assert f('3','0',32+i*.5)=='3'
 for i in range(60):assert f('3','4',42+i*.5)=='3' # different exact target resets 30 seconds
 assert f('3','4',72.)=='4'
 assert f('4','3',73)=='4' and f('4',None,73.6,False)=='4' and f('4','3',74.2)=='4' and f('4','3',75.21)=='3'
 assert f('3','0',76)=='3' and f('3','0',78)=='3' # stale gap cannot count
 print('30s exact-target narrowing / 1s widening / target reset / unknown / stale PASS')
