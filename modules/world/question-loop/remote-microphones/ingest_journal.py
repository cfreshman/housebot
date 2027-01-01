"""Receiver journal: assign immutable packet earliest receipt UTC, ACK exact hash only after durable archive commit."""
import base64,copy,json,sqlite3,time,math
from pathlib import Path
from relay_spool import packet_identity
import ingest_core_durable as ingest
import sensor_archive
class Journal:
    def __init__(self,path):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.d=sqlite3.connect(path,timeout=10,check_same_thread=False)
        self.d.executescript("""PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS receipt(id TEXT PRIMARY KEY,sha TEXT NOT NULL,t REAL NOT NULL,accepted INTEGER NOT NULL DEFAULT 0);
        CREATE INDEX IF NOT EXISTS receipt_time ON receipt(t);
        CREATE TABLE IF NOT EXISTS checkpoint(id INTEGER PRIMARY KEY CHECK(id=1),state TEXT NOT NULL);""")
        if "observed_ns" not in [r[1] for r in self.d.execute("PRAGMA table_info(receipt)")]: self.d.execute("ALTER TABLE receipt ADD COLUMN observed_ns INTEGER")
        self.d.commit()
        self.last_prune=0
    def prepare(self,items):
        result=[]
        with self.d:
            for pid,sha,p in items:
                row=self.d.execute('SELECT sha,t,accepted,observed_ns FROM receipt WHERE id=?',(pid,)).fetchone()
                if row:
                    if row[0]!=sha:raise ValueError('immutable packet hash mismatch')
                    result.append((pid,sha,p,row[1],bool(row[2]),row[3] if row[3] is not None else round(row[1]*1e9)))
                else:
                    observed_ns=time.time_ns()
                    prior=self.d.execute("SELECT max(t) FROM receipt").fetchone()[0]
                    # Index-only tie-break; actual sampled receipt and native clocks remain independent.
                    t=observed_ns/1e9 if prior is None else max(observed_ns/1e9,math.nextafter(prior,math.inf))
                    self.d.execute('INSERT INTO receipt(id,sha,t,accepted,observed_ns) VALUES(?,?,?,0,?)',(pid,sha,t,observed_ns))
                    result.append((pid,sha,p,t,False,observed_ns))
        return result
    def restore(self):
        row=self.d.execute('SELECT state FROM checkpoint WHERE id=1').fetchone()
        if not row:return {},{}
        tracks,stats=json.loads(row[0])
        for t in tracks.values():t['rolling']=base64.b64decode(t['rolling'])
        return tracks,stats
    def acknowledge(self,rows,tracks,stats):
        snapshot=copy.deepcopy(tracks)
        for t in snapshot.values():t['rolling']=base64.b64encode(t['rolling']).decode()
        state=json.dumps([snapshot,stats],separators=(',',':'))
        with self.d:
            self.d.executemany('UPDATE receipt SET accepted=1 WHERE id=? AND sha=?',[(x[0],x[1]) for x in rows])
            self.d.execute('INSERT OR REPLACE INTO checkpoint VALUES(1,?)',(state,))
            now=time.time()
            if now-self.last_prune>3600:
                self.d.execute('DELETE FROM receipt WHERE accepted=1 AND t<?',(now-sensor_archive.WEEK,))
                self.last_prune=now
class DurableIngest(ingest.Ingest):
    def __init__(self,state,peers):
        super().__init__(state,peers)
        spool=sensor_archive.spool_policy(self.state)
        if spool is None:raise ValueError('durable receiver requires configured hot ingress')
        if len(peers)!=1:raise ValueError('durable receiver must have one source')
        source=next(iter(peers.values()))
        self.journal=Journal(sensor_archive.source_shard(spool[0],source)/'packet-receipts.sqlite')
        self.tracks,self.native_stats=self.journal.restore()
    def immutable_batch(self,peer,envelopes):
        source=self.peers.get(peer)
        if not source:raise ValueError('unenrolled source')
        items=[]
        for envelope in envelopes:
            p=envelope['packet'];pid,sha,_=packet_identity(p)
            if p.get('source')!=source or pid!=envelope['packetId'] or sha!=envelope['packetSha256']:raise ValueError('invalid immutable packet identity')
            items.append((pid,sha,p))
        if len(set(x[0] for x in items))!=len(items):raise ValueError('duplicate packet within batch')
        with self.lock:
            rows=self.journal.prepare(items)
            if all(r[4] for r in rows):return [{'packetId':x[0],'packetSha256':x[1]} for x in rows]
            # The relay sends one FIFO batch at a time. A previous ACK can leave a
            # prefix already accepted; never reapply it or reset source-relative state.
            previous=(copy.deepcopy(self.tracks),copy.deepcopy(self.native_stats))
            self.writer.begin();self.pending_markers={}
            try:
                for pid,sha,p,t,acked,observed_ns in rows:
                    if acked:continue
                    if t<time.time()-sensor_archive.WEEK:raise ValueError('pending packet outside archive retention')
                    self.packet(peer,{**p,"_receipt":{"packetId":pid,"packetSha256":sha,"receivedUtcNs":observed_ns,"archiveIndexUtc":t}},now=t)
                self.writer.finish(True)
                self.journal.acknowledge(rows,self.tracks,self.native_stats)
            except Exception:
                if self.writer.batch:self.writer.finish(False)
                self.tracks,self.native_stats=previous;self.pending_markers=None
                raise
            markers=self.pending_markers;self.pending_markers=None
            for target,data in markers.items():self.marker(target,data)
            return [{'packetId':x[0],'packetSha256':x[1]} for x in rows]


