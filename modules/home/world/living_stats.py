"""Housebot living stats: durable textual event projection and fail-safe dry-run hooks."""
import argparse,collections,datetime as dt,hashlib,json,math,pathlib,sqlite3,time
from zoneinfo import ZoneInfo
UTC=dt.timezone.utc
TAXONOMY={
 'person.seated-transition-candidate':('Possible sitting transition','sustained measured stereo geometry; personal activity unverified','event',False),
 'person.standing-transition-candidate':('Possible standing transition','sustained measured stereo geometry; personal activity unverified','event',False),
 'person.displacement-observed-candidate':('Displacement candidate','coherent measured displacement; walking not verified','event',False),
 'person.posture-observed-interval':('Observed posture interval','continuous measured standing-like or seated-like body; gaps excluded','interval',False),
 'person.sustained-coverage-region-change':('Sustained coverage-region transition','exact observed receipts; not semantic room or walking','event',False),
 'home.entered':('Entered apartment','confirmed passage only','event',True),
 'home.left':('Left apartment','confirmed passage only','event',True),
 'home.away':('Apartment away interval','confirmed empty-to-occupied boundary pair only','interval',True),
 'home.count.corrected':('Owner-reported count correction','user report, not passage','event',False),
 'home.estimate.revised':('Unsupported occupancy estimate revised','sensor evidence audit, not a physical passage or manual count','event',False),
 'room.region.changed':('Camera coverage region change','observed estimated region, not semantic room visit','event',False),
 'portal.crossing.candidate':('Possible doorway crossing','provisional tracker geometry; not external departure','event',False),
 'portal.exit.candidate':('Possible unmapped exit','provisional, destination unknown','event',False),
 'track.observed':('Anonymous track observed','sensor evidence, not person identity','event',False),
 'track.lost':('Anonymous track observation lost','sensor evidence; not departure','event',False),
 'track.reacquired':('Anonymous track reacquired','sensor evidence; not arrival','event',False),
 'track.reset':('Tracker reset','instrumentation event','event',False),
 'object.image.changed':('Tracked image position changed','2D sensor observation, movement cause unknown','event',False),
 'audio.classifier':('Audio classifier observation','unlocalized classifier only','interval',False),
 'bathroom.visited':('Bathroom visits','requires observed validated semantic room transition or explicit report','event',False),
 'tea.made':('Tea made','requires observed validated action or explicit report','event',False),
 'coffee.purchased':('Coffee / Dunkin purchases','requires explicit user report or authorized evidence; not inferred from outing','event',False),
 'bedtime.started':('Bedtime','requires explicit evidence, not camera absence','event',False),
 'wake.started':('Waking up','requires explicit evidence, not first camera appearance','event',False)
}
DAILY_MAP={**{k:k for k in TAXONOMY if k.startswith('person.')},'coverage-region-changed':'room.region.changed','portal-crossed':'portal.crossing.candidate','exit-into-unmapped-area':'portal.exit.candidate','track-observed':'track.observed','track-observation-lost':'track.lost','track-reacquired':'track.reacquired','tracker-reset':'track.reset','object-image-position-change':'object.image.changed','audio-classifier-event':'audio.classifier'}
def stamp(x,tz=UTC):
 try:
  if isinstance(x,(int,float)) and not isinstance(x,bool):return float(x) if math.isfinite(x) else None
  d=dt.datetime.fromisoformat(x.replace('Z','+00:00'))
  return (d if d.tzinfo else d.replace(tzinfo=tz)).timestamp()
 except (ValueError,AttributeError,TypeError):return None
def iso(x,tz=UTC):return dt.datetime.fromtimestamp(x,tz).isoformat()
def load(p):
 try:return json.loads(p.read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return {}
def hashid(*v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:32]
def open_read(p,timeout=.5):return sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=timeout)
def taxonomy():
 return [{'type':k,'label':v[0],'meaning':v[1],'measurement':v[2],'supportsConfirmedHook':v[3],'availability':'evidence-required' if k in ('bathroom.visited','tea.made','coffee.purchased','bedtime.started','wake.started','home.away') else 'instrumented'} for k,v in TAXONOMY.items()]
class Store:
 def __init__(self,path):
  self.db=sqlite3.connect(path,timeout=2)
  self.db.row_factory=sqlite3.Row
  self.db.execute('pragma journal_mode=WAL')
  self.db.executescript('''create table if not exists events(id text primary key,type text,status text,start real,end real,source text,sourceid text,body text,ingested real);
create index if not exists living_events_type_time on events(type,start,end);
create table if not exists coverage(slot integer primary key,at real,world integer,living integer,kitchen integer);
create table if not exists occupancy(slot integer primary key,at real,body text);
create table if not exists hooks(id text primary key,type text,enabled integer,created real,action text,body text);
create table if not exists outbox(id text primary key,hookid text,eventid text,created real,state text,body text,unique(hookid,eventid));
create table if not exists meta(key text primary key,value text);
''')
 def meta(self,k,d=None):
  r=self.db.execute('select value from meta where key=?',(k,)).fetchone()
  return json.loads(r[0]) if r else d
 def setmeta(self,k,v):self.db.execute('insert into meta values(?,?) on conflict(key) do update set value=excluded.value',(k,json.dumps(v)))
 def hook_save(self,id,type,enabled,now,action='station-preview',prompt=None):
  if type not in TAXONOMY:raise ValueError('unknown event type')
  if action not in ('station-preview','llm-preview'):raise ValueError('unknown preview action')
  if not id or len(id)>80:raise ValueError('invalid hook ID')
  if prompt is not None and (not isinstance(prompt,str) or len(prompt)>4000):raise ValueError('invalid preview prompt')
  previous=self.db.execute('select type,enabled,created,action,body from hooks where id=?',(id,)).fetchone()
  start=previous['created'] if previous and previous['type']==type and bool(previous['enabled'])==enabled and previous['action']==action and json.loads(previous['body']).get('action',{}).get('prompt')==prompt else now
  body={'id':id,'eventType':type,'enabled':enabled,'createdAt':iso(start),'action':{'type':action,'mode':'dry-run',**({'prompt':prompt} if prompt is not None else {})},'instrumented':TAXONOMY[type][3],'minStatus':'confirmed','delivery':'only newly observed confirmed evidence; no retroactive delivery'}
  self.db.execute('insert into hooks values(?,?,?,?,?,?) on conflict(id) do update set type=excluded.type,enabled=excluded.enabled,created=excluded.created,action=excluded.action,body=excluded.body',(id,type,int(enabled),start,action,json.dumps(body)))
  self.db.commit();return body
 def add(self,type,status,start,end,source,sourceid,evidence,now,live=False):
  if type not in TAXONOMY or start is None or end is None or end<start or end>now+.5:return None
  eid=hashid(source,sourceid,type)
  body={'id':eid,'type':type,'status':status,'startAt':iso(start),'endAt':iso(end),'durationSeconds':round(end-start,3),'source':source,'sourceEventId':sourceid,'evidence':evidence}
  cur=self.db.execute('insert or ignore into events values(?,?,?,?,?,?,?,?,?)',(eid,type,status,start,end,source,sourceid,json.dumps(body,separators=(',',':')),now))
  if not cur.rowcount:return eid
  if live and status=='confirmed' and 0<=now-end<=30:
   for h in self.db.execute('select * from hooks where enabled=1 and type=? and created<=?',(type,end)).fetchall():
    oid=hashid(h['id'],eid);out={'id':oid,'hookId':h['id'],'eventId':eid,'eventType':type,'state':'dry-run','createdAt':iso(now),'action':json.loads(h['body'])['action'],'event':{'startAt':body['startAt'],'source':source,'status':status},'note':'Preview only; no LLM, message, or external action dispatched.'}
    self.db.execute('insert or ignore into outbox values(?,?,?,?,?,?)',(oid,h['id'],eid,now,'dry-run',json.dumps(out,separators=(',',':'))))
  return eid
 def import_daily(self,path,now):
  if not path.is_file():return
  watermark=int(self.meta('dailyRowid',0))
  with open_read(path) as src:
   rows=src.execute('select rowid,body from events where rowid>? order by rowid limit 1500',(watermark,)).fetchall()
  for rid,raw in rows:
   q=json.loads(raw);type=DAILY_MAP.get(q.get('kind'))
   if type:
    status='candidate' if type.startswith('portal.') or type.endswith('-candidate') else 'sensor-observed'
    self.add(type,status,stamp(q.get('startAt')),stamp(q.get('endAt')),'daily-event-ledger',q['id'],{'originalKind':q.get('kind'),'cameraSource':q.get('source'),'subject':q.get('subject'),'receipt':q.get('evidence'),'description':q.get('description')},now)
   watermark=rid
  self.setmeta('dailyRowid',watermark)
 def import_home(self,home,now):
  for c in home.get('userCorrections') or []:
   t=stamp(c.get('reportedAt'))
   self.add('home.count.corrected','user-reported',t,t,'home-occupancy',c.get('id'),{'expectedCount':c.get('expectedCount'),'previousExpectedCount':c.get('previousExpectedCount'),'basis':'owner report; not a detected crossing'},now)
  for r in home.get('estimateRevisions') or []:
   if r.get('source')!='evidence-review' or r.get('kind')!='unsupported-promotion-invalidated':continue
   t=stamp(r.get('appliedAt'));self.add('home.estimate.revised','evidence-revision',t,t,'home-occupancy',r.get('id'),r,now)
  # Deduplicate by authoritative passage ID and exact shared camera observation receipts.
  for c in home.get('acceptedCrossings') or []:
   if c.get('direction') not in ('entry','exit') or not c.get('id') or not c.get('portalId') or not c.get('anonymousTrack') or not c.get('beforeReceipts') or not c.get('afterReceipts'):continue
   t=stamp(c.get('observedAt'));typ='home.entered' if c['direction']=='entry' else 'home.left'
   if t is None:continue
   # Use exact canonical passage ID; overlapping receipts and identical anonymous track
   # may be duplicate source reports. Never merge unrelated people by time/class.
   canonical=c['id'];receipt=set(flatten(c['beforeReceipts']+c['afterReceipts']))
   for old in self.db.execute("select body from events where type=? and source='home-occupancy' and start between ? and ?",(typ,t-3,t+3)).fetchall():
    e=json.loads(old[0]);v=e.get('evidence') or {}
    prior=set(flatten((v.get('beforeReceipts') or [])+(v.get('afterReceipts') or [])))
    if v.get('portalId')==c['portalId'] and v.get('anonymousTrack')==c['anonymousTrack'] and receipt&prior:canonical=e['sourceEventId'];break
   self.add(typ,'confirmed',t,t,'home-occupancy',canonical,c,now,live=True)
  # Away is only derivable from accepted count transitions with an actual confirmed exit and entry.
  # Old passage records without before/after count are not retroactively assumed.
  events=[json.loads(r[0]) for r in self.db.execute("select body from events where type in ('home.entered','home.left','home.count.corrected','home.estimate.revised') order by start,id")]
  pending=None
  for e in events:
   ev=e['evidence']
   if e['type'] in ('home.count.corrected','home.estimate.revised'):pending=None
   elif e['type']=='home.left' and isinstance(ev.get('countBefore'),int) and ev['countBefore']>0 and ev.get('countAfter')==0:pending=e
   elif e['type']=='home.entered':
    if pending and ev.get('countBefore')==0 and isinstance(ev.get('countAfter'),int) and ev['countAfter']>0:
     self.add('home.away','confirmed',stamp(pending['startAt']),stamp(e['startAt']),'home-occupancy',hashid(pending['id'],e['id']),{'departureEventId':pending['id'],'arrivalEventId':e['id'],'basis':'confirmed boundary pair; intervening unobserved crossings remain possible'},now,live=False)
    pending=None
 def sample_coverage(self,health,now):
  at=stamp(health.get('at'))
  if at is None or not -.5<=now-at<=3:return
  slot=int(at//10)
  src=health.get('sources') or {};world=(health.get('world') or {}).get('fresh') is True
  flags=[int(bool((src.get(k) or {}).get('feedFresh'))) for k in ('living','kitchen')]
  self.db.execute('insert or ignore into coverage values(?,?,?,?,?)',(slot,at,int(world),*flags))
 def sample_occupancy(self,home,now):
  at=stamp(home.get('asOf'))
  if home.get('schema')!=1 or at is None or not -.5<=now-at<=3:return
  c=home.get('lastUserCorrection') or {};passage=home.get('lastConfirmedCrossing') or {};revision=home.get('lastEstimateRevision') or {}
  body={k:home.get(k) for k in ('expectedCount','expectedCountStatus','visibleConfirmedCount','visibleCountStatus','observedInsideCount','cameraVisibleCounts','worldEvidenceFresh','graphVersion','lastObservationAt','entryCount','exitCount','coverageUnknown')}
  body.update({'at':iso(at),'lastCorrectionId':c.get('id'),'lastConfirmedPassageId':passage.get('id'),'lastEstimateRevisionId':revision.get('id')})
  self.db.execute('insert or ignore into occupancy values(?,?,?)',(int(at//10),at,json.dumps(body,separators=(',',':'))))
 def step(self,state,now):
  self.import_daily(state/'daily-event-ledger.sqlite',now)
  self.import_home(load(state/'home-occupancy-ledger.json'),now)
  self.sample_coverage(load(state/'perception-health.json'),now)
  self.sample_occupancy(load(state/'home-occupancy.json'),now)
  self.setmeta('lastPollAt',now);self.db.commit()
def flatten(x):
 out=[]
 for v in x:
  if isinstance(v,list):out.extend(flatten(v))
  elif isinstance(v,(int,str)) and not isinstance(v,bool):out.append(str(v))
 return out
def bucket_floor(t,tz,b):
 d=dt.datetime.fromtimestamp(t,tz)
 if b=='year':return dt.datetime(d.year,1,1,tzinfo=tz)
 if b=='month':return dt.datetime(d.year,d.month,1,tzinfo=tz)
 if b=='week':d=d-dt.timedelta(days=d.weekday())
 return dt.datetime(d.year,d.month,d.day,tzinfo=tz)
def bucket_next(d,b):
 if b=='year':return d.replace(year=d.year+1)
 if b=='month':return d.replace(year=d.year+(d.month==12),month=1 if d.month==12 else d.month+1)
 return d+dt.timedelta(days=7 if b=='week' else 1)
def coverage(db,start,end):
 rows=db.execute('select at,world,living,kitchen from coverage where at>=? and at<? order by at',(start,end)).fetchall()
 observed=0.;both=0.;single=0.
 for a,b in zip(rows,rows[1:]):
  gap=b[0]-a[0]
  if not 0<gap<=15:continue
  if (a[2] or a[3]) and (b[2] or b[3]):observed+=gap
  if a[2] and a[3] and b[2] and b[3]:both+=gap
  if a[1] and b[1]:single+=gap
 return {'coverageStatus':'sampled' if len(rows)>1 and observed/max(.001,end-start)>=.9 else 'partial' if rows else 'unknown','observedCoverageSeconds':round(observed,2),'bothCameraCoverageSeconds':round(both,2),'worldCoverageSeconds':round(single,2),'coverageSampleCount':len(rows),'coverageNote':'Fresh feed summaries sampled every10s; not proof a particular action was visible. Unobserved intervals are unknown.'}
def query(db,kind,event,start,end,tz,bucket,limit):
 base={'schema':1,'kind':kind,'eventType':event,'startAt':iso(start,tz),'endAt':iso(end,tz),'timezone':str(tz),'source':'local text evidence','note':'Confirmed counts are observed lower bounds, not proof that missing/uninstrumented activity did not happen.'}
 if kind=='taxonomy':return base|{'taxonomy':taxonomy()}
 if kind=='regions':
  rows=db.execute("select body from events where type='room.region.changed' and start>=? and start<? order by start",(start,end)).fetchall()
  groups=collections.Counter()
  for r in rows:
   v=json.loads(r[0]);e=(v.get('evidence') or {}).get('receipt') or {};groups[(e.get('graphVersion'),e.get('fromZoneId'),e.get('toZoneId'))]+=1
  return base|{'routes':[{'graphVersion':g,'fromZoneId':a,'toZoneId':b,'observedReportCount':n} for (g,a,b),n in groups.most_common(limit)],'coverage':coverage(db,start,end),'note':'Actual estimated camera-coverage region changes only; not semantic room visits or continuous paths.'}
 if kind=='occupancy':
  rows=db.execute('select body from occupancy where at>=? and at<? order by at desc limit ?',(start,end,limit)).fetchall()
  return base|{'samples':[json.loads(r[0]) for r in reversed(rows)],'totalSamples':db.execute('select count(*) from occupancy where at>=? and at<?',(start,end)).fetchone()[0],'sampleIntervalSeconds':10,'coverage':coverage(db,start,end),'note':'Sampled expected and visible counts with explicit sensor uncertainty/correction; no reconstructed movement or geometry.'}
 if kind=='hooks':
  return base|{'subscriptions':[json.loads(x[0]) for x in db.execute('select body from hooks order by id')],'outbox':[json.loads(x[0]) for x in db.execute('select body from outbox order by created desc limit ?',(limit,))],'dispatchMode':'dry-run only; no external actions'}
 if event!='all' and event not in TAXONOMY:raise ValueError('unknown event type')
 clause='start<? and end>=?';args=[end,start]
 if event!='all':clause+=' and type=?';args.append(event)
 if kind=='events':
  rows=db.execute('select body from events where '+clause+' order by start desc,id desc limit ?',args+[limit]).fetchall()
  total=db.execute('select count(*) from events where '+clause,args).fetchone()[0]
  return base|{'events':[json.loads(x[0]) for x in reversed(rows)],'totalMatchingReports':total,'coverage':coverage(db,start,end)}
 if kind=='coverage':return base|{'coverage':coverage(db,start,end)}
 if kind not in ('series','durations'):raise ValueError('unsupported query')
 rows=db.execute('select type,status,start,end from events where '+clause,args).fetchall()
 bins=[];d=bucket_floor(start,tz,bucket)
 while d.timestamp()<end and len(bins)<730:
  nxt=bucket_next(d,bucket);a=max(start,d.timestamp());z=min(end,nxt.timestamp())
  counts=collections.Counter();duration=0.;observed_duration=0.
  for typ,st,t,u in rows:
   if a<=t<z:counts[st]+=1
   if st=='confirmed' and TAXONOMY[typ][2]=='interval':duration+=max(0,min(z,u)-max(a,t))
   if st=='sensor-observed' and typ=='person.posture-observed-interval':observed_duration+=max(0,min(z,u)-max(a,t))
  cov=coverage(db,a,z)
  bins.append({'startAt':iso(a,tz),'endAt':iso(z,tz),'label':d.strftime('%Y-%m-%d' if bucket in ('day','week') else '%Y-%m' if bucket=='month' else '%Y'),'confirmedCount':counts['confirmed'],'candidateCount':counts['candidate'],'userReportedCount':counts['user-reported'],'sensorObservedCount':counts['sensor-observed'],'evidenceRevisionCount':counts['evidence-revision'],'confirmedDurationSeconds':round(duration,3),'observedPostureDurationSeconds':round(observed_duration,3),'countComplete':False,**cov})
  d=nxt
 return base|{'bucket':bucket,'bins':bins,'taxonomy':next((x for x in taxonomy() if x['type']==event),None)}

def start_knowledge_archive(state):
 # Optional existing-observer archival sync; explicitly configured local derived DB.
 # A background thread keeps SQLite work separate from the live sampling loop.
 import sys,threading
 cfg=load(state/'knowledge-event-sync.json')
 if cfg.get('enabled') is not True:return
 folder=(state.parent/cfg['moduleDirectory']).resolve();db=(state.parent/cfg['database']).resolve()
 sys.path.insert(0,str(folder))
 def loop():
  from knowledge_event_sync import sync
  while True:
   try:r=sync(db,state/'living-events.sqlite',state/'daily-event-ledger.sqlite',limit=128)
   except Exception as exc:r={'status':'unavailable','errorType':type(exc).__name__}
   try:
    target=state/'knowledge-event-sync-status.json';tmp=target.with_suffix('.tmp');tmp.write_text(json.dumps({**r,'checkedAt':iso(time.time())},separators=(',',':')),encoding='utf8');tmp.replace(target)
   except OSError:pass
   time.sleep(30)
 threading.Thread(target=loop,name='knowledge-event-archive',daemon=True).start()
def main():
 p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--action',choices=['run','once','query','hook-save'],default='query');p.add_argument('--kind',choices=['taxonomy','series','events','durations','coverage','hooks','occupancy','regions'],default='series');p.add_argument('--event',default='all');p.add_argument('--start');p.add_argument('--end');p.add_argument('--timezone',default='America/New_York');p.add_argument('--bucket',choices=['day','week','month','year'],default='day');p.add_argument('--limit',type=int,default=50);p.add_argument('--hook-id');p.add_argument('--hook-action',choices=['station-preview','llm-preview'],default='station-preview');p.add_argument('--hook-prompt');p.add_argument('--enabled',choices=['true','false'],default='true');a=p.parse_args()
 s=pathlib.Path(a.state);path=s/'living-events.sqlite';now=time.time()
 if a.action=='query':
  tz=ZoneInfo(a.timezone);end=stamp(a.end,tz) if a.end else now;start=stamp(a.start,tz) if a.start else end-7*86400
  if start is None or end is None or start>=end or end-start>3660*86400:raise ValueError('invalid time range')
  with open_read(path) as db:print(json.dumps(query(db,a.kind,a.event,start,end,tz,a.bucket,max(1,min(a.limit,500))),separators=(',',':')))
  return
 m=Store(path)
 if a.action=='hook-save':print(json.dumps(m.hook_save(a.hook_id,a.event,a.enabled=='true',now,a.hook_action,a.hook_prompt)));return
 if not m.db.execute('select 1 from hooks where id=?',('coming-home-preview',)).fetchone():
  m.hook_save('coming-home-preview','home.entered',True,now)
 if a.action=='run':start_knowledge_archive(s)
 while True:
  try:m.step(s,time.time())
  except (sqlite3.OperationalError,OSError,ValueError) as e:m.db.rollback();print(type(e).__name__,str(e),flush=True)
  if a.action=='once':return
  time.sleep(2)
if __name__=='__main__':main()

