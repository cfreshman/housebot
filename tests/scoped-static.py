from pathlib import Path
import importlib.util, json, tempfile, hashlib
root=Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module
m=load('scoped',root/'tools/scoped-static.py')
G='public/housebot/guest/'
H='site/public/housebot/'
leaf=G+'overlay.mjs'; app=G+'guest.mjs'; shell=G+'index.html'; unrelated=H+'unrelated.mjs'
baseline={leaf:b'export const ready=true;',app:b'import "./overlay.mjs?v=old";',shell:b'<script src="./guest.mjs?v=old"></script>',unrelated:b'unchanged'}
nodes={n:{'group':'guest' if n.startswith(G) else 'hub','refs':{},'routes':[{'host':'example.invalid','route':'/'+Path(n).name}]} for n in baseline}
nodes[app]['refs']={leaf:'./overlay.mjs'}
nodes[shell]['refs']={app:'./guest.mjs'}
def sha(b):return hashlib.sha256(b).hexdigest()
with tempfile.TemporaryDirectory() as directory:
    d=Path(directory); (d/'catalog.json').write_text(json.dumps({'schema':1,'assets':nodes}))
    assert m.load_catalog(d/'catalog.json')==nodes
    change={leaf:baseline[leaf]+b'\n// updated'}
    out=d/'package';result=m.build(nodes,baseline,change,out,root/'tools/scoped-static-guest-cas.py')
    assert result['changed']==3 and result['routes']==3 and unrelated not in result['assets']
    assert m.prepare(nodes,baseline,{leaf:baseline[leaf]})=={}
    p=out/'guest'; files=d/'existing'; files.mkdir()
    for n,b in baseline.items():
        q=files/n;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b)
    cas=load('cas',p/'guest-static-cas.py')
    assert cas.install(p,files,'check')['files']==3
    q=files/leaf;q.write_bytes(b'changed since review')
    try:cas.install(p,files,'check')
    except ValueError:pass
    else:raise AssertionError('stale preimage accepted')
    q.write_bytes(baseline[leaf])
    if __import__('os').name=='posix':
        assert cas.install(p,files,'activate')['files']==3
        assert (files/leaf).read_bytes()==change[leaf]
        assert cas.install(p,files,'restore')['files']==3
        assert all((files/n).read_bytes()==b for n,b in baseline.items())
    print('PASS neutral exact dependency closure, no-op, sealed CAS and stale preimage rejection; POSIX apply/restore when supported')