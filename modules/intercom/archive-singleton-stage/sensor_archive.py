"""Local bounded historical sensor archive, preserving original bytes and calibration receipts."""
import argparse, datetime as dt, hashlib, json, os, re, sqlite3, time, zlib, heapq, shutil
from pathlib import Path
from contextlib import closing
HOUR=3600
WEEK=7*86400
PAT=re.compile(r"sensor-(\d{10})\.sqlite$")
def policy(state):
    try:
        cfg=json.loads((Path(state)/"historical-sensor-policy.json").read_text(encoding="utf-8-sig"))
        p=Path(cfg["root"]).resolve()
        if cfg.get("enabled") is not True or not p.is_absolute() or cfg.get("retentionSeconds")!=WEEK:return None
        return p
    except (OSError,ValueError,KeyError,TypeError):return None
def spool_policy(state):
    """Optional durable hot tier, explicitly configured; archive retention stays in E."""
    try:
        cfg=json.loads((Path(state)/"historical-sensor-policy.json").read_text(encoding="utf-8-sig"))
        root=Path(cfg["remoteIngestRoot"]).resolve()
        if cfg.get("enabled") is not True or not root.is_absolute() or policy(state)==root:return None
        limit=int(cfg["remoteIngestMaxBytes"]);reserve=int(cfg["remoteIngestMinFreeBytes"])
        if limit<=0 or reserve<=0:return None
        return root,limit,reserve
    except (OSError,ValueError,KeyError,TypeError):return None
def retention(state,live):
    return WEEK if policy(state) is not None else live
def partition(root,t):
    return root/("sensor-%010d.sqlite"%int(t//HOUR))
def source_shard(root,source):
    if not isinstance(source,str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}",source):raise ValueError("invalid archive shard source")
    path=Path(root)/"by-source"/source
    if not path.resolve().is_relative_to(Path(root).resolve()):raise ValueError("invalid archive shard path")
    return path
def partition_paths(root,source,h,spool=None):
    name="sensor-%010d.sqlite"%h
    yield Path(root)/name   # Legacy shared archive remains readable, never moved.
    try:
        shard=source_shard(root,source)
        yield shard/name
        yield shard/"cold-ingress"/name
        if spool is not None:yield source_shard(spool,source)/name
    except ValueError:pass
def hour_range(start,end):
    return range(int(start//HOUR),int(end//HOUR)+1)
def connect(path,write=False,shared_writer=False):
    if not write:return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)
    d=sqlite3.connect(path,timeout=3,check_same_thread=not shared_writer)
    d.executescript("""PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;
    CREATE TABLE IF NOT EXISTS sample(source TEXT NOT NULL,media TEXT NOT NULL,t REAL NOT NULL,sha TEXT NOT NULL,meta TEXT NOT NULL,body BLOB NOT NULL,geometry INTEGER NOT NULL,PRIMARY KEY(source,media,t,sha));
    CREATE INDEX IF NOT EXISTS sample_interval ON sample(source,media,t);""")
    return d
INSERT_SAMPLE="""INSERT INTO sample VALUES(?,?,?,?,?,?,?) ON CONFLICT(source,media,t,sha)
 DO UPDATE SET meta=excluded.meta,geometry=excluded.geometry WHERE excluded.geometry>sample.geometry"""
class PartitionWriter:
    """One serialized writer per independently owned source shard, one durable commit per received batch."""
    def __init__(self):
        self.connections={}
        self.batch=False
        self.touched=set()
    def begin(self):
        if self.batch:raise RuntimeError("archive transaction already open")
        self.batch=True;self.touched=set()
    def insert(self,path,values):
        d=self.connections.get(path)
        if d is None:
            d=connect(path,True,shared_writer=True)
            d.execute("PRAGMA wal_autocheckpoint=8192")
            d.execute("PRAGMA synchronous=FULL") # durable batch commit before acknowledging network receipt
            self.connections[path]=d
        if self.batch:
            self.touched.add(path)
            return d.executemany(INSERT_SAMPLE,values).rowcount
        with d:return d.executemany(INSERT_SAMPLE,values).rowcount
    def finish(self,commit=True):
        try:
            for path in self.touched:
                d=self.connections[path]
                if commit:d.commit()
                else:d.rollback()
        finally:
            self.batch=False;self.touched=set()
            # Close previous, now-idle hourly shards after transaction handoff. One receiver owns one source.
            newest=max(self.connections,default=None,key=lambda p:p.name)
            for path in list(self.connections):
                if path!=newest:self.connections.pop(path).close()
    def close(self):
        if self.batch:self.finish(False)
        for d in self.connections.values():d.close()
        self.connections.clear()

def store(root,rows,stats=None,shard=False,writer=None):
    by={}
    for t,m,b in rows:
        if not isinstance(t,(int,float)) or not time.time()-WEEK<=t<=time.time()+1 or hashlib.sha256(b).hexdigest()!=m.get("sha256"):continue
        body=b
        if m.get("mediaType")=="audio-native":
            compressed=zlib.compress(b,1)
            if len(compressed)<len(b):
                body=compressed
                m={**m,"storageCodec":"zlib","uncompressedByteCount":len(b)}
        if stats is not None:
            stats["rawBytes"]=stats.get("rawBytes",0)+len(b)
            stats["storedBytes"]=stats.get("storedBytes",0)+len(body)
        destination=source_shard(root,m["source"]) if shard else Path(root)
        if shard:destination.mkdir(parents=True,exist_ok=True)
        by.setdefault(partition(destination,t),[]).append((m["source"],m["mediaType"],t,m["sha256"],json.dumps(m,separators=(",",":"),ensure_ascii=False),body,int(bool(m.get("worldGeometryEligible")))))
    count=0
    for path,values in by.items():
        if writer is not None:
            count+=writer.insert(path,values)
        else:
            with closing(connect(path,True)) as d, d:
                count+=d.executemany(INSERT_SAMPLE,values).rowcount
    return count
def archived(state,source,start,end,media):
    root=policy(state)
    if root is None:return []
    now=time.time();start=max(start,now-WEEK);end=min(end,now+.25)
    if end<start:return []
    upper=end+1 if media=="audio-window" else end
    out=[];spool=spool_policy(state)
    for h in hour_range(start,upper):
        for path in partition_paths(root,source,h,spool[0] if spool else None):
            if not path.is_file():continue
            try:
                with closing(connect(path)) as d:
                    rows=d.execute("SELECT t,meta,body FROM sample WHERE source=? AND media=? AND t>=? AND t<=? ORDER BY t",(source,media,start,upper)).fetchall()
                for t,raw,b in rows:
                    m=json.loads(raw)
                    if m.get("storageCodec")=="zlib":
                        try:
                            expected=int(m["uncompressedByteCount"])
                            if not 0<expected<=1048576:continue
                            decoder=zlib.decompressobj()
                            b=decoder.decompress(b,expected+1)
                            if len(b)!=expected or not decoder.eof or decoder.unused_data:continue
                        except (ValueError,KeyError,zlib.error):continue
                    if hashlib.sha256(b).hexdigest()!=m.get("sha256"):continue
                    if media=="audio-window":
                        a=dt.datetime.fromisoformat(m["startAt"].replace("Z","+00:00")).timestamp()
                        if a>=end or t<=start:continue
                    out.append((t,m,b))
            except (OSError,sqlite3.Error,ValueError,KeyError):continue
    return merge([],out)
def metadata(state,source,start,end,media):
    """Read the index only; preserve acquisition time and declared sample bounds.
    Payload integrity is checked separately when a selected sample is replayed.
    """
    root=policy(state)
    if root is None:return
    now=time.time();start=max(start,now-WEEK);end=min(end,now+.25)
    if end<=start:return
    upper=end+1 if media=="audio-window" else end
    def from_partition(path):
        if not path.is_file():return
        try:
            with closing(connect(path)) as d:
                for t,sha,raw in d.execute("SELECT t,sha,meta FROM sample WHERE source=? AND media=? AND t>=? AND t<=? ORDER BY t,sha",(source,media,start,upper)):
                    try:
                        m=json.loads(raw)
                        if m.get("sha256")!=sha or m.get("source")!=source:continue
                        if media=="audio-window":
                            a=dt.datetime.fromisoformat(m["startAt"].replace("Z","+00:00")).timestamp()
                            if a>=end or t<=start:continue
                        elif not start<=t<end:continue
                        yield t,sha,m
                    except (ValueError,KeyError,TypeError):continue
        except (OSError,sqlite3.Error):return
    previous=None;spool=spool_policy(state)
    for h in hour_range(start,upper):
        for t,sha,m in heapq.merge(*(from_partition(p) for p in partition_paths(root,source,h,spool[0] if spool else None)),key=lambda x:(x[0],x[1])):
            key=t,sha
            if key==previous:continue
            previous=key
            yield t,m

def merge(live,history):
    out={}
    for t,m,b in history+live:
        k=(t,m.get("sha256"))
        if k not in out or m.get("worldGeometryEligible") or not out[k][1].get("worldGeometryEligible"):out[k]=(t,m,b)
    return sorted(out.values(),key=lambda x:x[0])
def expire(root,now):
    cutoff=now-WEEK
    for p in root.glob("sensor-*.sqlite"):
        m=PAT.fullmatch(p.name)
        if not m or (int(m[1])+1)*HOUR>cutoff:continue
        # Exact flat archive partitions only, never recursive.
        if p.resolve().parent!=root.resolve():continue
        try:p.unlink()
        except OSError:continue
        for suffix in ("-wal","-shm"):
            x=Path(str(p)+suffix)
            if x.resolve().parent==root.resolve() and x.exists():
                try:x.unlink()
                except OSError:pass
    # Only registered-layout child shards under this exact archive root. Never recurse
    # into a hot ingress spool or arbitrary nested data.
    for source in (root/"by-source").glob("*"):
        if not source.is_dir() or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}",source.name):continue
        if (root/"by-source").resolve().parent!=root.resolve() or source.resolve().parent!=(root/"by-source").resolve():continue
        expire(source,now)
        cold=source/"cold-ingress"
        if cold.is_dir() and cold.resolve().is_relative_to(root.resolve()):expire(cold,now)
def collect(state):
    from archive_collector_lease import collector_lease
    with collector_lease(state) as acquired:
        if not acquired:return False
        _collect_locked(Path(state).resolve(strict=True))
        return True
def _collect_locked(state):
    from local_clip_broker import live_samples,audio_disk_samples,optional
    state=Path(state);root=policy(state)
    if root is None:raise SystemExit("Archive policy disabled")
    root.mkdir(parents=True,exist_ok=True)
    seen={};last_prune=0;stored=0
    while policy(state)==root:
        now=time.time()
        try:
            cameras=[x["id"] for x in optional(state/"station-room.json").get("cameras",[]) if isinstance(x.get("id"),str)]
            sources=[(src,"video-frame") for src in cameras]+[(src,"audio-window") for src in ("pc-mic","pc-mic-echo-cancelled","pc-mic-postgain")]
            rows=[];pending=[];latest={}
            for src,media in sources:
                data=audio_disk_samples(state,now-6,now,src) if media=="audio-window" else live_samples(state,src,now-8,now,media)
                for t,m,b in data:
                    latest[src]=m["observedAt"]
                    k=(src,media,t,m["sha256"]);v=int(bool(m.get("worldGeometryEligible")))
                    if seen.get(k,-1)>=v:continue
                    rows.append((t,m,b));pending.append((k,v))
            if rows:
                stored+=store(root,rows)
                for k,v in pending:seen[k]=v
            seen={k:v for k,v in seen.items() if now-k[2]<90}
            if now-last_prune>60*10:expire(root,now);last_prune=now
            status={"schema":1,"at":now,"retentionSeconds":WEEK,"sampledVideoOnly":True,"sourceLatest":latest,"storedOrPromotedSinceStart":stored,"error":None}
        except (OSError,ValueError,sqlite3.Error,KeyError,TypeError) as e:
            status={"schema":1,"at":now,"error":type(e).__name__}
        try:
            tmp=state/"historical-sensor-status.tmp";tmp.write_text(json.dumps(status,separators=(",",":")),encoding="utf-8");os.replace(tmp,state/"historical-sensor-status.json")
        except OSError:pass
        time.sleep(.85)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--state",required=True,type=Path);a=p.parse_args();collect(a.state)
