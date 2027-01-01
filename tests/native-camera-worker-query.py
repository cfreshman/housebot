"""Exact generated fresh/reference bundle and metadata-selection regression (no learned model)."""
import ast,hashlib,io,json,sys,tempfile,zipfile,time,types
from pathlib import Path
ROOT=Path(__file__).parent/'fixtures/native_camera_worker';candidate=ROOT/'matcher-after.py';original=ROOT/'matcher-before.py'
sha=lambda b:hashlib.sha256(b).hexdigest()
class ReachedNativeModel(Exception):pass
class Im:
    shape=(640,360,3)
def fixture(root,cache_has_source=False,fresh=True,wrong_source=False,wrong_frame=False,wrong_hash=False,wrong_size=False,bad_depth=False,bad_reference=False):
    root.mkdir();source='browser-neutral';ref=b'generated-ref';query=b'generated-fresh';depth=b'generated-depth';mapsha='frame-sha';job='bank-neutral';view=25
    def entry(s,name,raw):return {'sourceId':s,'file':name,'sha256':sha(raw),'bytes':len(raw),'width':360,'height':640}
    cached=entry(source if cache_has_source else 'browser-other','old.jpg',b'generated-old');r={'scanView':view,'file':'reference.jpg','sha256':sha(ref),'bytes':len(ref)}
    with zipfile.ZipFile(root/'bank.zip','w') as z:z.writestr('manifest.json',json.dumps({'jobId':job,'scanFrameTransformSha256':mapsha,'queries':[cached],'references':[r]}));z.writestr('reference.jpg',ref);z.writestr('old.jpg',b'generated-old')
    dm={'parentRetrievalJobId':job,'scanView':view,'referenceSha256':'wrong' if bad_reference else sha(ref),'mapFrameSha256':mapsha,'depthSha256':sha(depth),'depthValidation':{'eligibleForDenseTransfer':not bad_depth}}
    with zipfile.ZipFile(root/'depth.zip','w') as z:z.writestr('manifest.json',json.dumps(dm));z.writestr('metric-depth.npz',depth)
    q=entry('wrong' if wrong_source else source,'query.jpg',query)
    if wrong_hash:q['sha256']='different'
    if wrong_size:q['bytes']+=1
    with zipfile.ZipFile(root/'query.zip','w') as z:z.writestr('manifest.json',json.dumps({'scanFrameTransformSha256':'wrong' if wrong_frame else mapsha,'queries':[q]}));z.writestr('query.jpg',query)
    argv=['fixture',source,str(root/'bank.zip'),str(root/'depth.zip'),str(root/'result.json')]+([str(root/'query.zip')] if fresh else []);return argv
# Execute the exact main, sha, and read functions up to the real model constructor.
def run(path,argv):
    t=ast.parse(path.read_text());chosen=[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name in ('main','sha','read')];seen=[]
    np=types.SimpleNamespace(load=lambda *a,**k:{},frombuffer=lambda b,dtype:b,uint8=object());cv2=types.SimpleNamespace(imdecode=lambda b,kind:(seen.append(b) or Im()),IMREAD_COLOR=1)
    def model(*a,**k):raise ReachedNativeModel(seen)
    ns=dict(os=__import__('os'),sys=types.SimpleNamespace(argv=argv),time=time,json=json,hashlib=hashlib,zipfile=zipfile,io=io,Path=Path,np=np,cv2=cv2,LoFTR=model,__file__=str(path));exec(compile(ast.Module(body=chosen,type_ignores=[]),'exact matcher query path','exec'),ns)
    try:ns['main']()
    except ReachedNativeModel as e:return ('native-boundary',e.args[0])
    except (StopIteration,AssertionError) as e:return (type(e).__name__,seen)
    raise AssertionError('model boundary not reached')
with tempfile.TemporaryDirectory() as t:
    t=Path(t);fresh=fixture(t/'new-source');assert run(original,fresh)[0]=='StopIteration';assert run(candidate,fresh)==('native-boundary',[b'generated-ref',b'generated-fresh'])
    assert run(candidate,fixture(t/'legacy-fresh',cache_has_source=True))==('native-boundary',[b'generated-ref',b'generated-fresh'])
    assert run(candidate,fixture(t/'legacy-only',cache_has_source=True,fresh=False))==('native-boundary',[b'generated-ref',b'generated-old'])
    assert run(candidate,fixture(t/'no-fresh-no-cache',fresh=False))[0]=='StopIteration'
    for n,opts in [('wrong-source',dict(wrong_source=True)),('wrong-frame',dict(wrong_frame=True)),('wrong-hash',dict(wrong_hash=True)),('wrong-size',dict(wrong_size=True)),('bad-depth',dict(bad_depth=True)),('bad-reference',dict(bad_reference=True))]:assert run(candidate,fixture(t/n,cache_has_source=True,**opts))[0] in ('AssertionError','StopIteration')
print('exact original failure reproduced and candidate fresh new-source reaches native model boundary; legacy/no-fresh behavior and six source/frame/hash/bytes/depth/reference failures verified; no model run')
