from pathlib import Path
import shutil
p=Path('before/browser_sensor_ingest.py');s=p.read_text()
def sub(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
sub('import ingress_spool','import ingress_spool\nfrom browser_archive_outbox import ArchiveOutbox')
sub('        self.video=None','        self.outbox=ArchiveOutbox(self,archive)\n        self.video=None')
sub("                if accepted:return {'ok':True,'type':'sample-receipt'", """                if accepted or self.outbox.pending(pid):return {'durability':'archive' if accepted else 'durable-ingress','archivePending':not bool(accepted),'ok':True,'type':'sample-receipt'""")
a=s.index('        self.writer.begin()');b=s.index('            if state:self.d.execute',a)
s=s[:a]+"""        with self.d:
            self.d.execute('BEGIN IMMEDIATE')
            self.outbox.put(pid,src,t,rows,self.capacity_snapshot)
"""+s[b:]
sub('        self.registry(force=row[3] is None)','        self.outbox.wake.set()\n        self.registry(force=row[3] is None)')
sub("'duplicate':False,'derivedWindows':len(derived)","'duplicate':False,'durability':'durable-ingress','archivePending':True,'derivedWindows':len(derived)")
sub("                    ingress_spool.migrate_one(self.state,src)","""                    with self.lock:earliest=self.outbox.oldest(src)
                    # Earlier pending hours must not be copied out from under
                    # the writer. Older verified hours may still migrate.
                    ingress_spool.migrate_one(self.state,src,now=min(time.time(),earliest) if earliest else None)""")
sub('        self.writer.close();self.d.close()','        self.outbox.close();self.writer.close();self.d.close()')
Path('candidate/browser_sensor_ingest.py').write_text(s,encoding='utf8')
for name in ['sensor-publisher.mjs','sensor-priority.mjs','sensor-protocol.mjs']:
 shutil.copyfile(Path('before')/name,Path('candidate')/name)

