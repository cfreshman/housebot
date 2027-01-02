from pathlib import Path
import sys,json,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'));import workspace_release_transaction as t
class Lifecycle:
 def __init__(self):self.state={n:{'pid':i+1,'route':n} for i,n in enumerate(('receiver','publisher'))};self.trace=[]
 def inspect(self,n):return self.state[n].copy()
 def idle(self):return True
 def drain(self,n,old):assert self.state[n]==old;self.trace.append(('drain',n));self.state[n]=None
 def resume(self,n,old):self.state[n]={'pid':len(self.trace)+11,'route':n};self.trace.append(('resume',n));return self.state[n].copy()
 def ready(self,n,expected):assert self.state[n]==expected
with tempfile.TemporaryDirectory(prefix='light-transaction-') as d:
 base=Path(d).resolve();stage=base/'assembly';stage.mkdir();body={};receipt={'files':{},'componentPaths':{}}
 for key in t.LIGHT_SCOPE:
  path=t.target(stage,key);path.parent.mkdir(parents=True,exist_ok=True);b=('new:'+key).encode();body[key]=b
  if key.endswith(('bridge.mjs','mcp.cjs','publisher-entry.mjs','owner-cli.cjs')):
   p=('old:'+key).encode();path.write_bytes(p);receipt['files'][key]=t.digest(p)
 (stage/'assembly.json').write_bytes(t.encoded(receipt));owner=Lifecycle();folder=base/'plan';t.prepare(stage,folder,body,{n:owner.inspect(n) for n in ('receiver','publisher')});t.execute(stage,folder,owner)
 assert all(t.target(stage,k).read_bytes()==b for k,b in body.items());assert owner.trace[:4]==[('drain','publisher'),('drain','receiver'),('resume','receiver'),('resume','publisher')];t.execute(stage,folder,owner,rollback=True)
 for k in body:assert t.file_hash(t.target(stage,k))==receipt['files'].get(k)
 assert json.loads((stage/'assembly.json').read_bytes())==receipt
 try:t.owner_names(set(t.LIGHT_SCOPE)-{next(iter(t.LIGHT_SCOPE))});raise AssertionError('partial scope accepted')
 except ValueError:pass
print('Exact 14-file receiver+publisher scoped activation and rollback fixture passed')
