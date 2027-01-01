from pathlib import Path
f=Path('candidate/browser_sensor_ingest.py')
s=f.read_text()
s=s.replace("previous=self.d.execute('SELECT sha,t,observed_ns,accepted FROM packet WHERE id=?',(pid,)).fetchone()", """# Read archived and pending in the same SQLite snapshot. A concurrent
            # archive commit must not turn an ACK retry into another derivative.
            previous=self.d.execute('SELECT sha,t,observed_ns,accepted,EXISTS(SELECT 1 FROM browser_outbox o WHERE o.id=packet.id) FROM packet WHERE id=?',(pid,)).fetchone()""")
s=s.replace('t,observed,accepted=previous[1:]','t,observed,accepted,pending=previous[1:]')
s=s.replace('if accepted or self.outbox.pending(pid):','if accepted or pending:')
assert 'if accepted or pending:' in s and 'accepted,pending=previous' in s
f.write_text(s,encoding='utf8')
g=Path('candidate/browser_archive_outbox.py')
x=g.read_text()
if '    def pending(' in x:
 x=x[:x.index('    def pending(')]+x[x.index('    def oldest('):]
g.write_text(x)

