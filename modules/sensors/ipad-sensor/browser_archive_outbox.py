"""Durable native and derived rows waiting for the existing hourly archive.
Only the existing receipt transaction can accept data. The drain never
holds the sensor registry lock or decides realtime eligibility.
"""
import hashlib,json,os,sqlite3,threading,time,zlib
from pathlib import Path

def dbopen(path):
    d=sqlite3.connect(path,timeout=3)
    d.execute('PRAGMA synchronous=FULL')
    return d

class ArchiveOutbox:
    def __init__(self,ingest,archive):
        self.engine=ingest
        self.state=ingest.state
        self.hot=ingest.hot
        self.db=self.hot[0]/'browser-sensor-receipts.sqlite'
        self.archive=archive
        self.stop=threading.Event()
        self.wake=threading.Event()
        self.last_error=None
        self.last_error_code=None;self.timing_lock=threading.Lock();self.timing_active=None;self.timing_last=None
        self.since=None
        self.committed=0
        self.last_ok=None
        self.registry_error=None;self.registry_failures=0
        self.failures=0
        self.capacity_error=None
        self.status_file=self.state/'browser-archive-health.json'
        ingest.d.executescript("""
        CREATE TABLE IF NOT EXISTS browser_outbox(
          ordinal INTEGER PRIMARY KEY AUTOINCREMENT,
          id TEXT NOT NULL UNIQUE,source TEXT NOT NULL,t REAL NOT NULL,
          size INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS browser_outbox_by_source ON browser_outbox(source,t);
        CREATE TABLE IF NOT EXISTS browser_outbox_row(
          packet TEXT NOT NULL, ord INTEGER NOT NULL,t REAL NOT NULL,
          meta TEXT NOT NULL,body BLOB NOT NULL,
          PRIMARY KEY(packet,ord)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS browser_outbox_usage(
          id INTEGER PRIMARY KEY CHECK(id=1),bytes INTEGER NOT NULL CHECK(bytes>=0));
        INSERT OR REPLACE INTO browser_outbox_usage VALUES(1,(SELECT coalesce(sum(size),0) FROM browser_outbox));
        """)
        self.thread=threading.Thread(target=self.run,name='browser-archive-drain',daemon=True)
        self.monitor=threading.Thread(target=self.report,name='browser-archive-status',daemon=True)
        self.thread.start();self.monitor.start()
    def oldest(self,src):
        return self.engine.d.execute('SELECT min(t) FROM browser_outbox WHERE source=?',(src,)).fetchone()[0]
    def put(self,pid,source,t,rows,capacity):
        # Same FULL SQLite transaction as accepted sample-clock checkpoint
        # and registry. Never acknowledge RAM, a failed write or a partial batch.
        db=self.engine.d
        payload=[]
        for j,(tx,meta,data) in enumerate(rows):
            if meta['source']!=source or hashlib.sha256(data).hexdigest()!=meta['sha256']:
                raise ValueError('Invalid pending archive hash')
            payload.append((pid,j,tx,json.dumps(meta,separators=(',',':')),data))
        size=sum(len(row[4])+len(row[3].encode()) for row in payload)
        if not db.in_transaction:raise RuntimeError('No active durable receipt transaction')
        used=db.execute('SELECT bytes FROM browser_outbox_usage WHERE id=1').fetchone()[0]
        if capacity['blocked'] or size+used+capacity['usedBytes']>self.hot[1] or capacity['freeBytes']-size<self.hot[2]:
            self.capacity_error='configured-ingress-capacity'
            raise ValueError('Durable ingress capacity blocked')
        db.execute('INSERT INTO browser_outbox(id,source,t,size) VALUES(?,?,?,?)',(pid,source,t,size))
        db.executemany('INSERT INTO browser_outbox_row VALUES(?,?,?,?,?)',payload)
        db.execute('UPDATE browser_outbox_usage SET bytes=bytes+? WHERE id=1',(size,))
        self.capacity_error=None
    def mark_stage(self,stage):
        now=time.perf_counter_ns()
        with self.timing_lock:
            if self.timing_active is None:self.timing_active={'start':now,'stage':stage,'at':now,'spans':[]};return
            t=self.timing_active
            t['spans'].append({'stage':t['stage'],'ms':round((now-t['at'])/1e6,3)})
            t['stage']=stage;t['at']=now
    def finish_stage(self,error=None):
        now=time.perf_counter_ns()
        with self.timing_lock:
            t=self.timing_active
            if t is not None:
                t['spans'].append({'stage':t['stage'],'ms':round((now-t['at'])/1e6,3)})
                self.timing_last=dict(ms=round((now-t['start'])/1e6,3),spans=t['spans'],errorType=type(error).__name__ if error else None,sqliteCode=getattr(error,'sqlite_errorcode',None) if error else None)
            self.timing_active=None
    def timing_snapshot(self):
        now=time.perf_counter_ns()
        with self.timing_lock:
            t=self.timing_active
            active=None if t is None else dict(stage=t['stage'],ageMs=round((now-t['start'])/1e6,3),stageMs=round((now-t['at'])/1e6,3),spans=list(t['spans']))
            return dict(active=active,last=self.timing_last)

    def publish(self,d,writer,job):
        self.mark_stage('archive.read-outbox')
        pid,src,stamp,size=job
        stored=d.execute('SELECT t,meta,body FROM browser_outbox_row WHERE packet=? ORDER BY ord',(pid,)).fetchall()
        rows=[(tx,json.loads(meta),body)for tx,meta,body in stored]
        if not rows or rows[0][1]['packetIdentity']!=pid or sum(len(m.encode())+len(b) for _,m,b in stored)!=size:
            raise ValueError('Incomplete journal batch')
        for tx,m,b in rows:
            if m['source']!=src or hashlib.sha256(b).hexdigest()!=m['sha256']:raise ValueError('Journal data changed')
        self.mark_stage('archive.begin')
        writer.begin()
        try:
            self.mark_stage('archive.store')
            self.archive.store(self.hot[0],rows,shard=True,writer=writer)
            self.mark_stage('archive.commit')
            writer.finish(True)
        except BaseException:
            if writer.batch:writer.finish(False)
            raise
        self.mark_stage('archive.verify-readback')
        # Read back exact rows, including a previous commit followed by crash.
        # Do not infer durability from INSERT row count or metadata alone.
        for tx,m,b in rows:
            path=self.archive.partition(self.archive.source_shard(self.hot[0],src),tx)
            check=writer.connections.get(path)
            if check is None:check=self.archive.connect(path,False)
            try:
                result=check.execute('SELECT meta,body FROM sample WHERE source=? AND media=? AND t=? AND sha=?',
                    (src,m['mediaType'],tx,m['sha256'])).fetchone()
                if not result:raise ValueError('Archive row absent')
                meta=json.loads(result[0])
                body=zlib.decompress(result[1]) if meta.get('storageCodec')=='zlib' else result[1]
                if meta.get('packetIdentity')!=m['packetIdentity'] or body!=b:raise ValueError('Archive readback failed')
            finally:
                if path not in writer.connections:check.close()
        self.mark_stage('archive.receipt-update')
        with d:
            if d.execute('UPDATE packet SET accepted=1 WHERE id=? AND source=? AND t=?',(pid,src,stamp)).rowcount!=1:
                raise ValueError('Receipt not found')
            d.execute('DELETE FROM browser_outbox_row WHERE packet=?',(pid,))
            if d.execute('DELETE FROM browser_outbox WHERE id=?',(pid,)).rowcount!=1:raise ValueError('Pending receipt missing')
            d.execute('UPDATE browser_outbox_usage SET bytes=bytes-? WHERE id=1',(size,))
            self.mark_stage('archive.receipt-commit')
    def run(self):
        d=dbopen(self.db);writers={}
        try:
            while not self.stop.is_set():
                self.wake.clear()
                try:
                    job=d.execute('SELECT id,source,t,size FROM browser_outbox ORDER BY ordinal LIMIT 1').fetchone()
                    if not job:self.wake.wait(1.);continue
                    key=job[1]
                    if key not in writers:writers[key]=self.archive.PartitionWriter()
                    self.since=time.time();self.mark_stage('archive.dequeue')
                    self.publish(d,writers[key],job)
                    self.finish_stage();self.committed+=1;self.last_ok=time.time();self.last_error=None;self.last_error_code=None
                except Exception as exc:
                    self.finish_stage(exc);self.failures+=1;self.last_error=type(exc).__name__;self.last_error_code=getattr(exc,"sqlite_errorcode",None)
                    self.stop.wait(.5)
                finally:self.since=None
        finally:
            for w in writers.values():w.close()
            d.close()
    def report(self):
        d=dbopen(self.db)
        try:
            while not self.stop.is_set():
                try:
                    count,first,size=d.execute('SELECT (SELECT count(*) FROM browser_outbox),(SELECT min(t) FROM browser_outbox),bytes FROM browser_outbox_usage WHERE id=1').fetchone()
                    now=time.time();age=round(max(0,now-first)*1000)if count else 0
                    reason=self.capacity_error or self.last_error
                    if not self.thread.is_alive():reason='drain-stopped'
                    status='error' if reason else 'stalled' if age>=15000 else 'pending' if count else 'current'
                    msg=dict(at=round(now*1000),status=status,pid=os.getpid(),pending=count,bytes=size,
                       oldestPendingMs=age,committed=self.committed,lastVerifiedMs=round(self.last_ok*1000)if self.last_ok else None,
                       failures=self.failures,error=reason,sqliteErrorCode=self.last_error_code,ingestTiming=self.engine.timing_snapshot() if hasattr(self.engine,"timing_snapshot") else None,drainTiming=self.timing_snapshot(),registryPending=self.registry_error is not None,
                       registryError=self.registry_error,registryFailures=self.registry_failures)
                    temp=self.status_file.with_suffix('.'+str(os.getpid())+'.tmp')
                    temp.write_text(json.dumps(msg,separators=(',',':')),encoding='utf8')
                    os.replace(temp,self.status_file)
                except (OSError,sqlite3.Error):pass
                self.stop.wait(.5)
        finally:d.close()
    def close(self):
        self.stop.set();self.wake.set();self.monitor.join(1.);self.thread.join(1.)

