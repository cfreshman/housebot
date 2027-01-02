"""Small normal static release preparation: explicit public asset graph,
content-hash cache tokens, exact existing static CAS manifests. No live writes.
"""
from pathlib import Path
import hashlib,json,re,sys,argparse
sha=lambda b:hashlib.sha256(b).hexdigest()
def write(path,b):
 path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b)
def load_catalog(path):
 d=json.loads(path.read_bytes());nodes=d['assets'];assert isinstance(nodes,dict) and nodes
 for target,row in nodes.items():
  assert row['group'] in ('hub','guest') and target.startswith('site/public/housebot/' if row['group']=='hub' else 'public/housebot/guest/')
  assert '..' not in Path(target).parts and '\\' not in target and row['routes']
  for route in row['routes']:assert re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?', route['host']) is not None and route['route'].startswith('/') and '..' not in route['route']
  for child,ref in row.get('refs',{}).items():assert child in nodes and child!=target and ref.startswith(('./','/'))
 return nodes
def replace_ref(data,ref,child):
 s=data.decode('utf-8');pattern=re.escape(ref)+r'(?:\?v=[A-Za-z0-9._-]+)?(?=["\'])'
 s,n=re.subn(pattern,lambda _:ref+'?v='+sha(child)[:16],s)
 if n!=1:raise ValueError('Expected one exact reference '+ref)
 return s.encode('utf8')
def prepare(nodes,baseline,changes):
 if not changes or not set(changes)<=set(nodes):raise ValueError('Explicit reviewed changed assets required')
 if set(baseline)!=set(nodes):raise ValueError('Exact baseline catalog required')
 out={};visiting=set()
 def update(n):
  if n in out:return out[n]
  if n in visiting:raise ValueError('Asset reference cycle')
  visiting.add(n);data=changes.get(n,baseline[n])
  for child,ref in nodes[n].get('refs',{}).items():
   b=update(child)
   if b!=baseline[child]:data=replace_ref(data,ref,b)
  visiting.remove(n);out[n]=data;return data
 for n in nodes:update(n)
 return {n:b for n,b in out.items() if b!=baseline[n]}
def build(nodes,baseline,changes,out,guest_template):
 if out.exists():raise ValueError('New review folder required')
 result=prepare(nodes,baseline,changes);out.mkdir();routes=[]
 for group in ('hub','guest'):
  rows=[]
  for n in sorted(result):
   if nodes[n]['group']!=group:continue
   row={'target':n,'before':sha(baseline[n]),'after':sha(result[n])}
   rows.append(row);write(out/group/'prior'/n,baseline[n]);write(out/group/'static-payload'/n,result[n])
   for route in nodes[n]['routes']:routes.append({**route,**row})
  if not rows:continue
  raw=(json.dumps(rows,indent=2)+'\n').encode();write(out/group/'static-manifest.json',raw)
  if group=='guest':
   source=guest_template.read_text(encoding='utf8')
   source,n=re.subn(r"(?m)^EXPECTED=.*$",lambda _: 'EXPECTED='+repr({r['target'] for r in rows}),source);assert n==1
   source,n=re.subn(r"(?m)^H='[a-f0-9]{64}'$",lambda _: "H='"+sha(raw)+"'",source);assert n==1
   if source.count('len(rows)!=len(EXPECTED)')!=1:raise ValueError('Unexpected guest operator template')
   compile(source,'guest-static-cas.py','exec');write(out/group/'guest-static-cas.py',source.encode())
 write(out/'routes.json',(json.dumps(routes,indent=2)+'\n').encode())
 return {'changed':len(result),'routes':len(routes),'assets':list(sorted(result))}
def main():
 p=argparse.ArgumentParser();p.add_argument('--catalog',type=Path,required=True);p.add_argument('--snapshot',type=Path,required=True);p.add_argument('--baseline-manifest',type=Path,required=True);p.add_argument('--change',action='append',required=True,help='target=reviewed local body file');p.add_argument('--out',type=Path,required=True);p.add_argument('--guest-template',type=Path,default=Path(__file__).with_name('scoped-static-guest-cas.py'));a=p.parse_args()
 nodes=load_catalog(a.catalog);lock=json.loads(a.baseline_manifest.read_bytes());assert set(lock)==set(nodes)
 baseline={}
 for n,row in nodes.items():
  f=a.snapshot/row['group']/n;assert f.is_file() and not f.is_symlink();b=f.read_bytes();assert sha(b)==lock[n],n;baseline[n]=b
 changes={}
 for arg in a.change:
  target,sep,file=arg.partition('=');assert sep and target in nodes and target not in changes;changes[target]=Path(file).read_bytes()
 print(json.dumps(build(nodes,baseline,changes,a.out,a.guest_template)))
if __name__=='__main__':main()
