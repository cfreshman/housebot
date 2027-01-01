"""Durable FIFO for one enrolled microphone relay. No unacknowledged eviction."""
import hashlib,json,sqlite3,time,shutil
from pathlib import Path
class CapacityBlocked(RuntimeError):pass
def packet_identity(packet):
    ident=[packet['source'],packet['epoch'],packet.get('kind','derived'),packet['sequence']]
    if not all(isinstance(x,str) and x for x in ident[:3]) or type(ident[3]) is not int or ident[3]<0:raise ValueError('invalid packet identity')
    canonical=json.dumps(packet,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
    return hashlib.sha256(json.dumps(ident,separators=(',',':')).encode()).hexdigest(),hashlib.sha256(canonical).hexdigest(),canonical
class DurableFIFO:
    def __init__(self,path,max_bytes=1_000_000_000,min_free=256_000_000):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.max_bytes=max_bytes;self.min_free=min_free
        self.d=sqlite3.connect(self.path,timeout=15)
        self.d.executescript("""PRAGMA auto_vacuum=INCREMENTAL; PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
          CREATE TABLE IF NOT EXISTS pending(ordinal INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE NOT NULL,sha TEXT NOT NULL,queued REAL NOT NULL,body BLOB NOT NULL,size INTEGER NOT NULL);
          CREATE TABLE IF NOT EXISTS totals(id INTEGER PRIMARY KEY CHECK(id=1),size INTEGER NOT NULL);
          INSERT OR IGNORE INTO totals VALUES(1,0);""")
    def put(self,packet):
        pid,sha,body=packet_identity(packet)
        with self.d:
            existing=self.d.execute('SELECT sha FROM pending WHERE id=?',(pid,)).fetchone()
            if existing:
                if existing[0]!=sha:raise ValueError('packet identity collision')
                return pid
            if self.d.execute('SELECT size FROM totals WHERE id=1').fetchone()[0]+len(body)>self.max_bytes or shutil.disk_usage(self.path.parent).free<self.min_free+len(body):
                raise CapacityBlocked('durable microphone queue is full; capture backpressure')
            self.d.execute('INSERT INTO pending(id,sha,queued,body,size) VALUES(?,?,?,?,?)',(pid,sha,time.time(),body,len(body)))
            self.d.execute('UPDATE totals SET size=size+? WHERE id=1',(len(body),))
        return pid
    def head(self,n=8):
        return [{'packetId':pid,'packetSha256':sha,'packet':json.loads(body)} for pid,sha,body in self.d.execute('SELECT id,sha,body FROM pending ORDER BY ordinal LIMIT ?',(n,))]
    def ack(self,expected,reply):
        # Never delete a partial, unexpected, or mismatched ACK.
        if not isinstance(reply,list) or [(x.get('packetId'),x.get('packetSha256')) for x in reply]!=[(x['packetId'],x['packetSha256']) for x in expected]:raise ValueError('uncertain packet ACK')
        with self.d:
            for item in expected:
                p=(item['packetId'],item['packetSha256'])
                found=self.d.execute('SELECT size FROM pending WHERE id=? AND sha=?',p).fetchone()
                if found:
                    self.d.execute('DELETE FROM pending WHERE id=? AND sha=?',p)
                    self.d.execute('UPDATE totals SET size=size-? WHERE id=1',(found[0],))
    def health(self):
        n,t=self.d.execute('SELECT count(*),min(queued) FROM pending').fetchone()
        return {'pendingPackets':n,'pendingBytes':self.d.execute('SELECT size FROM totals').fetchone()[0],'oldestSeconds':max(0,time.time()-t) if t else 0,'maxBytes':self.max_bytes}
    def compact(self):
        self.d.execute('PRAGMA wal_checkpoint(PASSIVE)');self.d.execute('PRAGMA incremental_vacuum(128)')
    def close(self):self.d.close()

