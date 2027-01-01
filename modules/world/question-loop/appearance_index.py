"""Passive, rolling numerical record of local appearance transitions, no capture or inference."""
import argparse,sys,os
from pathlib import Path
HERE=Path(__file__).resolve().parent
if __name__=='__main__':
    sys.path.insert(0,str(HERE))
for env in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ.setdefault(env,'1')
import sqlite3,datetime,time,hashlib,json,re,uuid
from contextlib import closing
import local_clip_broker as ring
import sensory_workspace as sw
from visual_events import VisualEvents,key
from visual_stream import stamp
def utc(t):return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat(timespec='microseconds')
def paths(state):return Path(state)/'sensory-cues'/'visual-transitions'
def read(p):return json.loads(p.read_bytes())
def write(path,x):
    tmp=path.with_name('.'+uuid.uuid4().hex+'.new')
    try:
        tmp.write_text(sw.canonical(x),encoding='utf8')
        for i in range(4):
            try:os.replace(tmp,path);break
            except PermissionError:
                if i==3:raise
                time.sleep(.03)
    finally:
        if tmp.is_file():tmp.unlink()
def sources(state):
    c=sw.config()
    if not c.get('enabled') or Path(c['state']).resolve()!=Path(state).resolve():return set()
    names={v['id']for v in read(Path(state)/'station-room.json')['cameras']
           if isinstance(v.get('id'),str) and re.fullmatch('[A-Za-z0-9_-]{1,80}',v['id'])}
    if isinstance(c.get('authorizedSources'),list):names.intersection_update(c['authorizedSources'])
    return names
def read_since(src,after,now):
    """Use only already-written slots. Skip old images before hashing their bytes."""
    count,size=ring.ring_spec(src)
    try:buf=ring.shared_memory.SharedMemory(name=ring.ring_name(src),create=False)
    except FileNotFoundError:return []
    frames=[]
    try:
        for i in range(count):
            pos=i*size
            h=ring.HEADER.unpack_from(buf.buf,pos)
            seq,n,b=h
            if not seq or seq&1 or not (0<n<size)or not b or n+b+ring.HEADER.size>size:continue
            start=pos+ring.HEADER.size
            try:
                obj=json.loads(bytes(buf.buf[start:start+n]))
                t=stamp(obj['observedAt'])
                if t<=after or not 0<=now-t<ring.RETENTION or obj['source']!=src or obj.get('mediaType')!='video-frame':continue
            except (ValueError,KeyError,TypeError,AttributeError):continue
            row=ring.read_slot(buf,src,i)
            if row and h==ring.HEADER.unpack_from(buf.buf,pos) and row[0]==obj:frames.append((t,*row))
    finally:buf.close()
    return sorted(frames,key=lambda x:x[0])
class Index:
    def __init__(self,folder):
        folder.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(folder/'observed.sqlite',timeout=3)
        self.db.executescript('''
          PRAGMA journal_mode=WAL;
          PRAGMA synchronous=NORMAL;
          PRAGMA secure_delete=ON;
          CREATE TABLE IF NOT EXISTS observations(source TEXT,at REAL,original TEXT,digest TEXT,registration TEXT,session TEXT,PRIMARY KEY(source,at,digest));
          CREATE TABLE IF NOT EXISTS differences(id TEXT PRIMARY KEY,source TEXT,at REAL,started REAL,reported REAL,score REAL,phase TEXT,note TEXT);
          CREATE INDEX IF NOT EXISTS differences_time ON differences(source,at);
        ''')
    def close(self):self.db.close()
    def store(self,samples,events,names,now):
        with self.db:
            self.db.executemany('INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?,?)',[s for s in samples if s[0] in names])
            self.db.executemany('INSERT OR IGNORE INTO differences VALUES(?,?,?,?,?,?,?,?)',[
                (v['id'],v['source'],stamp(v['laterCheckedAt']),stamp(v['startAt']),now,v['score'],v['measured']['status'],sw.canonical(v))
                 for v in events if v['source']in names])
            # Keep only rolling numerical metadata in this observer. Evidence explicitly
            # selected via the sensor workspace has its own normal immutable lifetime.
            self.db.execute('delete from observations where at<?',(now-ring.AUDIO_RETENTION,))
            self.db.execute('delete from differences where started<?',(now-ring.AUDIO_RETENTION,))
def tick(state,banks,index,token):
    started=time.time()
    active=sources(state);reports=[];samples=[]
    for name in list(banks):
        if name not in active or (banks[name].lastStamp and started-banks[name].lastStamp>ring.RETENTION):
            del banks[name]
    for name in sorted(active):
        if name not in banks:banks[name]=VisualEvents()
        bank=banks[name]
        for at,item,data in read_since(name,bank.lastStamp or 0.,started):
            if time.time()-at>=ring.RETENTION:continue
            try:events=bank.push(item,data)
            except (ValueError,TypeError,KeyError,IndexError,ArithmeticError):
                bank.counts['unusable']+=1
                continue
            reports+=events
            samples.append((name,at,item['observedAt'],item['sha256'],item.get('registrationGeneration'),token))
    if sources(state)!=active:
        banks.clear()
        return dict(status='scope-changed')
    index.store(samples,reports,active,time.time())
    return dict(status='active',observed=len(samples),transitions=len(reports),
                sources={name:{**dict(b.counts),'through':utc(b.lastStamp) if b.lastStamp else None}for name,b in banks.items()})
def observe(state,folder,duration=None):
    from perception_scheduler import exclusive_resource
    folder.mkdir(parents=True,exist_ok=True)
    with exclusive_resource(folder/'monitor.lock')as held:
        if not held:raise RuntimeError('An observer already owns this numerical index.')
        with closing(Index(folder))as index:
            token=uuid.uuid4().hex;started=time.time();cpu=time.process_time();banks={}
            base=dict(started=utc(started),session=token,pid=os.getpid(),ttlSeconds=ring.AUDIO_RETENTION)
            write(folder/'owner.json',base)
            while True:
                now=time.time()
                if duration is not None and now-started>duration:break
                if (folder/'stop.json').is_file() and read(folder/'stop.json').get('session')==token:break
                try:result=tick(state,banks,index,token)
                except (OSError,sqlite3.Error,KeyError,TypeError,ValueError)as e:result=dict(status='unavailable',reason=type(e).__name__)
                write(folder/'status.json',{**base,**result,'tickMs':round(1000*(time.time()-now),1),'cpuSeconds':round(time.process_time()-cpu,3),'checkedAt':utc(time.time())})
                time.sleep(max(.1,2-(time.time()-now)))
            write(folder/'status.json',{**base,'status':'stopped','checkedAt':utc(time.time())})
def main():
    state=Path(sw.config()['state']);folder=paths(state)
    sys.path.insert(0,str(state.parent/'src/housebot/runtime'))
    op=sys.argv[1]
    if op=='start':observe(state,folder)
    elif op=='status':print((folder/'status.json').read_text())
    elif op=='stop':
        owner=read(folder/'owner.json')
        write(folder/'stop.json',dict(session=owner['session'],at=utc(time.time())))
    else:raise ValueError('unknown operation')
if __name__=='__main__':main()
