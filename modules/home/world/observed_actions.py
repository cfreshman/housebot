import argparse,collections,json,math,pathlib,sqlite3,time,sys,os
from pose_event_candidates import Accumulator,observations,read,stamp,iso,stablekey
class Evidence:
 def __init__(self):
  self.pose=Accumulator();self.posture={};self.regions={};self.events=collections.deque(maxlen=100);self.seen=set();self.counts=collections.Counter()
 def emit(self,kind,a,b,detail,status='sensor-observed'):
  ids=list(dict.fromkeys(a['receiptIds']+b['receiptIds']));k=stablekey([kind,a['run'],a['track'],a['generations'],ids])
  if k in self.seen:return
  self.seen.add(k);self.counts[kind]+=1
  self.events.append(dict(id=k,kind=kind,status=status,source='measured-world-observation',trackRunId=a['run'],anonymousTrackId=a['track'],startAt=iso(a['at']),endAt=iso(b['at']),registrationGenerations=a['generations'],frameReceiptIds=ids,evidence=detail,rawRetained=False,identityVerified=False))
 def close(self,key):
  s=self.posture.pop(key,None)
  if s and s['count']>=3 and s['last']['at']-s['first']['at']>=.6:self.emit('person.posture-observed-interval',s['first'],s['last'],dict(posture=s['state'],distinctSamples=s['count'],observationIntervalOnly=True,coverageComplete=False))
 def step(self,rows,regions,now):
  self.pose.step(rows,now)
  for e in self.pose.events:
   if e['id'] not in self.seen:self.seen.add(e['id']);self.counts[e['kind']]+=1;self.events.append(e)
  for q in rows:
   k=q['run'],q['track'];s=self.posture.get(k);state=q['metrics']['posture']
   if s and (q['at']<=s['last']['at'] or q['receiptIds']==s['last']['receiptIds']):continue
   if s and (q['at']-s['last']['at']>1.2 or q['generations']!=s['last']['generations'] or state!=s['state']):self.close(k);s=None
   if state not in ('standing-like','seated-like'):continue
   if s:s['last']=q;s['count']+=1
   else:self.posture[k]=dict(first=q,last=q,state=state,count=1)
  for k,s in list(self.posture.items()):
   if now-s['last']['at']>1.2:self.close(k)
  for q in regions:
   k=q['run'],q['track'];s=self.regions.get(k);last=s['last'] if s else None
   if last and (q['at']<=last['at'] or q['receiptIds']==last['receiptIds']):continue
   if not last or q['at']-last['at']>1.2 or q['graph']!=last['graph'] or q['generations']!=last['generations']:
    self.regions[k]=s=dict(last=q,first=q,count=1,stable=None)
   else:
    s['last']=q
    if q['zone']!=s['first']['zone']:s['first']=q;s['count']=1
    else:s['count']+=1
   if s['count']>=3 and q['at']-s['first']['at']>=.8:
    prior=s['stable']
    if prior and q['zone']!=prior['zone'] and q['at']-prior['at']<=5:
     distance=math.hypot(q['position'][0]-prior['position'][0],q['position'][2]-prior['position'][2])
     if distance>=.25:self.emit('person.sustained-coverage-region-change',prior,q,dict(fromZoneId=prior['zone'],toZoneId=q['zone'],graphVersion=q['graph'],horizontalDisplacementMapUnits=round(distance,3),distinctAfterSamples=s['count'],physicalRoomOrWalkingNotVerified=True))
    s['stable']=q
  self.regions={k:s for k,s in self.regions.items() if now-s['last']['at']<=1.2}
def zone_rows(rows,world,now):
 if not world.get('worldEvidenceFresh') or stamp(world.get('asOf')) is None or not -.5<=now-stamp(world['asOf'])<=2:return []
 graph=world.get('graph') or {};zones={z['id'] for z in graph.get('zones',[]) if z.get('kind')=='camera-coverage-region'}
 if not graph.get('version'):return []
 out=[]
 for q in rows:
  for p in world.get('people',[]):
   if p.get('trackerRunId')!=q['run'] or p.get('upstreamTrackId')!=q['track'] or p.get('isCurrentlyObserved') is not True or p.get('currentZoneId') not in zones:continue
   if set((p.get('lastEvidence') or {}).get('sourceObservationIds') or [])!=set(q['receiptIds']):continue
   out.append(q|dict(zone=p['currentZoneId'],graph=graph['version']))
 return out
def ingest(L,e):
 a,b=stamp(e['startAt']),stamp(e['endAt'])
 L.insert(e['kind'],a,b,e['source'],e['anonymousTrackId'],dict(eventStatus=e['status'],proposalId=e['id'],trackRunId=e['trackRunId'],frameReceiptIds=e['frameReceiptIds'],registrationGenerations=e['registrationGenerations'],rawRetained=False,identityVerified=False,**e['evidence']),'Measured anonymous geometric evidence; not verified personal action.',[e['id']])
def main():
 p=argparse.ArgumentParser();p.add_argument('--state',required=True,type=pathlib.Path);p.add_argument('--seconds',type=float,default=20);p.add_argument('--write-ledger',action='store_true');p.add_argument('--heartbeat',type=pathlib.Path);a=p.parse_args()
 A=Evidence();written=set();start=time.monotonic();counts=collections.Counter();last_heartbeat=0;last_zone={};last_error=None
 if a.write_ledger:
  from daily_events import Ledger
  L=Ledger(a.state/'daily-event-ledger.sqlite')
 while not a.seconds or time.monotonic()-start<a.seconds:
  now=time.time();rows=observations(read(a.state/'station-room.json'),read(a.state/'camera-registration-validity.json'),now);z=zone_rows(rows,read(a.state/'zone-world-state.json'),now) if rows else [];A.step(rows,z,now);counts['distinctPoseSamples']=A.pose.counts['distinctObservedSamples'];
  for q in z:
   k=(q['run'],q['track']);ids=tuple(q['receiptIds'])
   if last_zone.get(k)!=ids:counts['distinctZoneSamples']+=1;last_zone[k]=ids
  last_zone={k:v for k,v in last_zone.items() if k in A.regions}
  if a.write_ledger:
   pending=[e for e in A.events if e['id'] not in written]
   if pending:
    try:
     for e in pending:ingest(L,e)
     L.db.commit();written.update(e['id'] for e in pending);last_error=None
    except sqlite3.OperationalError as e:L.db.rollback();last_error=type(e).__name__
  if a.heartbeat and now-last_heartbeat>=2:
   h={'schema':1,'mode':'numeric-candidate-and-observed-interval-only','asOf':iso(now),'pid':os.getpid(),'currentEligiblePoseRows':len(rows),'currentMatchedZoneRows':len(z),'counts':dict(counts),'eventCounts':dict(A.counts),'ledgerWriteEnabled':a.write_ledger,'ledgerAcceptedEventIds':len(written),'lastWriteError':last_error,'confirmedHooksEnabled':False,'rawRetained':False}
   tmp=a.heartbeat.with_name(a.heartbeat.name+'.'+str(os.getpid())+'.tmp')
   try:tmp.write_text(json.dumps(h,separators=(',',':')),encoding='utf8');os.replace(tmp,a.heartbeat);last_heartbeat=now
   except OSError:
    try:tmp.unlink(missing_ok=True)
    except OSError:pass
  time.sleep(.25)
 print(json.dumps(dict(counts=counts,eventCounts=A.counts,events=list(A.events),ledgerWritten=a.write_ledger)))
if __name__=='__main__':main()
