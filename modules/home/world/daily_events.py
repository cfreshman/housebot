import argparse, collections, datetime as dt, hashlib, json, math, pathlib, sqlite3, time
UTC=dt.timezone.utc
def stamp(v):
    try:
        return float(v) if isinstance(v,(int,float)) else dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
    except (AttributeError,ValueError,TypeError):return None
def iso(t):return dt.datetime.fromtimestamp(t,UTC).isoformat()
def day(t):return dt.datetime.fromtimestamp(t).astimezone().date().isoformat()
def digest(*x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:32]
def load(p):
    try:return json.loads(p.read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):return {}
def recent(t,now,age=2):return t is not None and -.5<=now-t<=age
class Ledger:
    def __init__(self,p):
        self.db=sqlite3.connect(p,timeout=2)
        self.db.execute('pragma journal_mode=WAL')
        self.db.executescript('''create table if not exists events(id text primary key,day text,start real,end real,kind text,source text,subject text,body text);create index if not exists events_day_time on events(day,start,id);create table if not exists summaries(day text primary key,asof real,body text);create table if not exists meta(key text primary key,value text);''')
        self.objects={}
    def insert(self,kind,t,end,source,subject,evidence,description,key):
        i=digest(kind,*key)
        body=dict(id=i,kind=kind,startAt=iso(t),endAt=iso(end),source=source,subject=subject,description=description,evidence=evidence)
        self.db.execute('insert or ignore into events values(?,?,?,?,?,?,?,?)',(i,day(t),t,end,kind,source,subject,json.dumps(body,separators=(',',':'))))
    def put(self,k,v):self.db.execute('insert into meta values(?,?) on conflict(key) do update set value=excluded.value',(k,json.dumps(v)))
    def get(self,k,default=None):
        r=self.db.execute('select value from meta where key=?',(k,)).fetchone()
        return json.loads(r[0]) if r else default
    def step(self,w,g,a,now):
        fresh=w.get('worldEvidenceFresh') is True and recent(stamp(w.get('asOf')),now)
        guards=g.get('sources',{}) if recent(stamp(g.get('updatedAt')),now) else {}
        seen=self.get('lastObservedAt')
        if fresh:
            for e in w.get('recentEvents',[]):
                t=stamp(e.get('observedAt')); k=e.get('kind')
                if t is None or t>now+.5 or k not in ('track-observed','track-reacquired','track-observation-lost','coverage-region-changed','portal-crossed','exit-into-unmapped-area','tracker-reset'):continue
                run=e.get('trackerRunId'); ident=e.get('trackId')
                if not run or not ident:continue
                ev=e.get('evidence') or {}
                if k=='track-observed':
                    desc='Anonymous body track observed in camera coverage region.'
                    seen=max(seen or t,t)
                elif k=='track-reacquired':
                    desc='Anonymous track reacquired after recorded observation loss; not a newly identified person.'
                    seen=max(seen or t,t)
                elif k=='tracker-reset':desc='Tracker reset; anonymous identities before and after are not established as the same person.'
                elif k=='track-observation-lost':desc='Observation ended; current location unknown (not evidence of leaving).'
                elif k=='coverage-region-changed':desc='Observed track changed estimated camera coverage region.'
                elif k=='portal-crossed':desc='Tracker reports estimated crossing of mapped portal.'
                else:desc='Tracker reports possible exit into unmapped area; destination unknown.'
                source=','.join(ev.get('sources') or []) or 'world-tracker'
                detail={x:e[x] for x in ('trackerRunId','trackId','zoneId','graphVersion','fromZoneId','toZoneId','portalId','portalLabel','portalStatus','lastConfirmedAt','lastKnownZoneId','previousObservationId','previousLossAt','absenceStartedAt') if x in e}
                detail.update({x:ev[x] for x in ('sources','sourceObservationIds','quality','registrationGenerations','matchedJoints') if x in ev})
                if k=='track-observation-lost':
                    end=t;t=stamp(e.get('lastConfirmedAt')) or t
                    key=[run,ident,e.get('observedAt')]
                else:end=t;key=[run,ident,e.get('observedAt'),e.get('portalId')]
                self.insert(k,t,end,source,ident,detail,desc,key)
            for p in w.get('people',[]):
                t=stamp(p.get('lastConfirmedAt'))
                if p.get('isCurrentlyObserved') is True and recent(t,now):seen=max(seen or t,t)
            # Only compare fresh, explicitly model-observed same-source object tracks.
            valid=set()
            for o in w.get('objectRegistry',{}).get('tracks',[]):
                id=o.get('id'); source=o.get('source'); gen=o.get('registrationGeneration'); guard=guards.get(source,{})
                t=stamp(o.get('lastModelObservedAt')); box=o.get('currentBboxNormalized')
                if (not id or not gen or not guard.get('validForWorldGeometry') or guard.get('registrationGeneration')!=gen
                    or o.get('state')!='observed-2d' or o.get('provenance')!='model-observed' or not recent(t,now)
                    or not isinstance(box,list) or len(box)!=4 or not all(isinstance(x,(int,float)) and math.isfinite(x) and 0<=x<=1 for x in box)):continue
                valid.add(id); center=((box[0]+box[2])/2,(box[1]+box[3])/2); frame=o.get('lastModelFrameVersion')
                if not frame:continue
                s=self.objects.get(id)
                if not s or s['gen']!=gen or t-s['t']>5:
                    self.objects[id]=dict(gen=gen,t=t,frame=frame,center=center,box=box,pending=None);continue
                if frame==s['frame']:continue
                old=s['center']; s.update(t=t,frame=frame)
                delta=math.dist(center,old)
                if delta<.035:s['pending']=None;continue
                if delta<.08:continue
                c=s['pending']
                if not c or math.dist(center,c['center'])>.035:
                    s['pending']=dict(center=center,t=t,frame=frame,count=1);continue
                c['count']+=1
                if c['count']<3 or t-c['t']<1:continue
                label=o.get('label','object')
                self.insert('object-image-position-change',c['t'],t,source,id,dict(registrationGeneration=gen,frameReceiptIds=[c['frame'],frame],beforeBbox=s['box'],afterBbox=box,normalizedCenterDisplacement=round(delta,3),evidenceType='same-source model-observed 2D shift'),f'Tracked {label} shifted in the camera image; physical movement or cause not established.',[id,gen,c['frame']])
                s.update(center=center,box=box,pending=None)
            self.objects={k:v for k,v in self.objects.items() if k in valid or now-v['t']<=5}
        if seen is not None:self.put('lastObservedAt',seen)
        # Audio only corroborating evidence, never label an action or identity.
        if recent(stamp(a.get('lastSuccessAt')),now,5):
            for e in a.get('recent',[]):
                t,end=stamp(e.get('startAt')),stamp(e.get('endedAt'))
                if t is None or end is None or end<t or end>now+.5:continue
                label=e.get('label');category=e.get('category')
                if not label or not category:continue
                self.insert('audio-classifier-event',t,end,a.get('source','mic'),category,{k:e.get(k) for k in ('category','label','peakScore','windows') }|{'model':a.get('model'),'notLocalized':True},f'Audio classifier reported {label}; source and activity unknown.',[a.get('source'),category,label,t])
        self.put('lastPollAt',now)
        # Only compact after an hour without a confirmed person observation AND fresh world at this poll.
        # Never claim room empty or run any inference solely because observation is absent.
        if fresh and seen is not None and now-seen>=3600 and now-(self.get('lastCompactionAt',0))>=300:
            self.compact(now)
            self.put('lastCompactionAt',now)
        self.db.commit()
    def compact(self,now):
        for (d,) in self.db.execute('select distinct day from events'):
            rows=self.db.execute('select id,kind,source,subject,start,end,body from events where day=? order by start,id',(d,)).fetchall()
            # Group only repeat sensor reports; preserve each event id and original event body.
            groups=[]; latest={}
            for i,k,src,sub,t,end,body in rows:
                key=[k,src,sub]
                if tuple(key) in latest and t-latest[tuple(key)]['last']<=300:
                    g=latest[tuple(key)];g['last']=max(g['last'],end);g['count']+=1;g['lastId']=i
                else: g=dict(key=key,first=t,last=end,count=1,firstId=i,lastId=i);groups.append(g);latest[tuple(key)]=g
            summary=dict(day=d,generatedAt=iso(now),eventCount=len(rows),counts=dict(collections.Counter(r[1] for r in rows)),groups=groups,note='Compact sensor evidence, not a reconstruction of unobserved events; exact durable text events remain queryable. No confirmed person report for at least one hour does not establish vacancy or continuous camera coverage.')
            self.db.execute('insert into summaries values(?,?,?) on conflict(day) do update set asof=excluded.asof,body=excluded.body',(d,now,json.dumps(summary,separators=(',',':'))))
    def read(self,d,limit=25):
        rows=self.db.execute('select body from events where day=? order by start desc,id desc limit ?',(d,limit)).fetchall()
        summary=self.db.execute('select body from summaries where day=?',(d,)).fetchone()
        return dict(day=d,total=self.db.execute('select count(*) from events where day=?',(d,)).fetchone()[0],events=[json.loads(r[0]) for r in reversed(rows)],summary=json.loads(summary[0]) if summary else None,lastPollAt=self.get('lastPollAt'),lastObservedAt=self.get('lastObservedAt'),note='All events are sensor reports; no personal identity or unobserved activities asserted.')
def main():
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--action',choices=['run','once','query'],default='run');p.add_argument('--date');p.add_argument('--limit',type=int,default=25);a=p.parse_args()
    s=pathlib.Path(a.state); l=Ledger(s/'daily-event-ledger.sqlite')
    if a.action=='query':print(json.dumps(l.read(a.date or day(time.time()),max(1,min(a.limit,100)))));return
    while True:
        try:l.step(load(s/'zone-world-state.json'),load(s/'camera-registration-validity.json'),load(s/'audio-events.json'),time.time())
        except sqlite3.OperationalError as e:print('ledger transient:',str(e),flush=True);l.db.rollback()
        if a.action=='once':return
        time.sleep(2)
if __name__=='__main__':main()


