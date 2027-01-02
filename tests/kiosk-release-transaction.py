import importlib.util,tempfile,json
from pathlib import Path
root=Path(__file__).parent;spec=importlib.util.spec_from_file_location('tx',root.parent/'tools/kiosk_unified_transaction.py');tx=importlib.util.module_from_spec(spec);spec.loader.exec_module(tx)
class Owner:
 def __init__(self):self.r={'pid':1,'idle':True,'ready':True,'binding':'queue-and-port-neutral'};self.drains=0;self.resumes=0;self.fail=False
 def inspect(self):return dict(self.r)
 def assert_stopped(self):assert not self.r['ready']
 def drain(self,r):assert r==self.r;self.drains+=1;self.r={**r,'ready':False}
 def resume(self,r):self.resumes+=1;self.r={**r,'pid':self.resumes+1,'ready':not self.fail};self.fail=False;return dict(self.r)
candidate={n:('new '+n).encode() for n in tx.SCOPE};before={n:('old '+n).encode() for n in tx.SCOPE};expected={n:{'before':tx.sha(before[n]),'after':tx.sha(candidate[n])} for n in tx.SCOPE}
with tempfile.TemporaryDirectory() as t:
 d=Path(t);(d/'web').mkdir();queue=d/'queue.json';queue.write_bytes(b'neutral queue unchanged')
 for n in tx.SCOPE:(d/n).write_bytes(before[n])
 o=Owner();review=tx.plan(d,expected,candidate);r=tx.execute(d,review,o);assert o.drains==o.resumes==1 and queue.read_bytes()==b'neutral queue unchanged';assert all((d/n).read_bytes()==candidate[n] for n in tx.SCOPE)
 assert tx.execute(d,review,o,rollback=True,active=r)['restored'];assert all((d/n).read_bytes()==review['before'][n] for n in tx.SCOPE)
 o.fail=True
 try:tx.execute(d,review,o);raise AssertionError('readiness failure not detected')
 except ValueError as e:assert 'readiness' in str(e)
 assert all((d/n).read_bytes()==review['before'][n] for n in tx.SCOPE) and o.r['ready'] and queue.read_bytes()==b'neutral queue unchanged'
 o.r['idle']=False;drains=o.drains
 try:tx.execute(d,review,o);raise AssertionError('busy owner accepted')
 except ValueError:pass
 assert o.drains==drains;o.r['idle']=True;(d/tx.SCOPE[0]).write_bytes(b'different')
 try:tx.execute(d,review,o);raise AssertionError('wrong preimage accepted')
 except ValueError:pass
 assert o.drains==drains
print('PASS exact candidate three-file transaction/rollback and failed readiness recovery with disposable owner; queue unchanged, busy and CAS refusal. No live owner adapter.')

with tempfile.TemporaryDirectory() as t:
 d=Path(t);(d/'web').mkdir();old={n:('old '+n).encode() for n in tx.SCOPE};new={**old,'web/index.html':b'new index'}
 for n in tx.SCOPE:(d/n).write_bytes(old[n])
 o=Owner();review=tx.plan(d,{n:{'before':tx.sha(old[n]),'after':tx.sha(new[n])} for n in tx.SCOPE},new)
 def served():return {n:tx.sha((d/n).read_bytes()) for n in tx.SCOPE if n.endswith(('.html','.js'))}
 a=tx.execute_static_index(d,review,o,served,lambda:True);assert a['serverRestart'] is False and not o.drains and not o.resumes
 tx.execute_static_index(d,review,o,served,lambda:True,rollback=True,active=a);assert all((d/n).read_bytes()==old[n] for n in tx.SCOPE)
 # If the postimage was not accepted, recover exact original bytes.
 def bad():return {n:tx.sha(old[n]) for n in tx.SCOPE if n.endswith(('.html','.js'))}
 try:tx.execute_static_index(d,review,o,bad,lambda:True);raise AssertionError('Rejected postimage accepted')
 except RuntimeError:pass
 assert all((d/n).read_bytes()==old[n] for n in tx.SCOPE) and not o.drains
print('PASS static index exact CAS, mismatch restore, no owner restart.')
