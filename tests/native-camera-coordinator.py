"""Generated coordinator dispatch fixture; no actual media, worker or state."""
from pathlib import Path
import ast,argparse,sys,types,tempfile,zipfile,json,hashlib,time,uuid,subprocess,contextlib,io
BASE=Path(__file__).parent
sha=lambda b:hashlib.sha256(b).hexdigest()
source='browser-neutral'
def run(root,prior,current,compare,registered=False,wrong=False):
    root.mkdir();state=root/'state';cal=state/'calibration';cal.mkdir(parents=True);bundles=root/'bundles';bundles.mkdir();(cal/'reference-display-transform.json').write_text('{}');mapsha=sha((cal/'reference-display-transform.json').read_bytes());check=root/'checkpoint.json'
    def bundle(name,m,body):
        q={**m,'file':'query.jpg','sha256':sha(body)};p=bundles/name
        with zipfile.ZipFile(p,'w') as z:z.writestr('manifest.json',json.dumps({'queries':[q]}));z.writestr('query.jpg',body)
        return p,q
    old,oq=bundle('old.zip',prior,b'old');check.write_text(json.dumps({'sources':{source:{'state':'ranked','queryBundle':old.name,'mapFrameSha256':mapsha,'ranked':[7,8],'attempts':[]}}}))
    (state/'camera-calibration-status.json').write_text(json.dumps({'sources':{source:{'validCameraGeometry':registered}}}));reg=cal/(source+'-registration.json')
    if registered:reg.write_text('{"registeredAt":"original","opticalModel":{"f":123}}')
    before=reg.read_bytes() if registered else None
    def read(p):
        try:return json.loads(p.read_text())
        except FileNotFoundError:return {}
    def put(p,v):p.write_text(json.dumps(v))
    current={**current,'source':source,'sha256':sha(b'current')};calls=[];n=0
    class Runtime:
        def __init__(self,*a):pass
        def feature(self,b):return b
        def compare(self,a,b):return compare
    def latest(s,age):return time.time(),current,b'current'
    def invoke(name,*args):
        nonlocal n
        if name=='create_fresh_query_bundle.py':
            n+=1;p,q=bundle(f'fresh-{n}.zip',{'sourceId':source,'width':current['width'],'height':current['height'],'captureClock':current['captureClock']},b'current');return {'state':'bundle-ready','bundle':str(p),'query':q}
        if name=='create_localization_depth_bundle.py':
            p=bundles/'depth.zip';m={'mapFrameSha256':mapsha,'scanView':args[0],'referenceSha256':'ref','depthSha256':'depth'}
            with zipfile.ZipFile(p,'w') as z:z.writestr('manifest.json',json.dumps(m))
            return {'bundle':str(p)}
        raise AssertionError(name)
    def serve(path):
        with zipfile.ZipFile(path) as z:m=json.loads(z.read('manifest.json'))
        calls.append(m['phase'])
        return {'result':{'results':[{'rankedDepthSupportedReferences':[{'scanView':7}]}]}} if m['phase']=='retrieve' else {'result':{'hypothesis':{'independentGeometryVerified':False}}}
    # Execute exact staged main/helper/load_query functions, mock only their existing providers.
    tree=ast.parse((BASE.parent/'modules/sensors/native-camera/automatic_offload_coordinator.py').read_text());selected=ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('main','ranked_query_change','load_query')],type_ignores=[])
    ns=dict(argparse=argparse,sys=sys,json=json,time=time,uuid=uuid,subprocess=subprocess,zipfile=zipfile,Path=Path,Runtime=Runtime,read=read,jsonatom=put,sources=lambda *a:[{'id':source}],latest=latest,STATE=state,ROOT=root,BUNDLES=bundles,CHECK=check,sha=sha,serve=serve,invoke=invoke)
    fake=types.ModuleType('native_enrolled_jobs');fake.dispatch_pending=lambda *a,**k:None;previous=sys.modules.get('native_enrolled_jobs');sys.modules['native_enrolled_jobs']=fake
    oldargv=sys.argv;sys.argv=['fixture'];exec(compile(selected,'exact candidate functions','exec'),ns)
    try:
        with contextlib.redirect_stdout(io.StringIO()):ns['main']();ns['main']()
    finally:
        sys.argv=oldargv
        if previous is None:sys.modules.pop('native_enrolled_jobs',None)
        else:sys.modules['native_enrolled_jobs']=previous
    assert (reg.read_bytes() if registered else None)==before
    return calls,read(check)
old={'sourceId':source,'width':720,'height':1280,'captureClock':{'streamEpoch':'same'}}
now={'width':360,'height':640,'captureClock':{'streamEpoch':'same'}}
with tempfile.TemporaryDirectory() as temp:
    t=Path(temp)
    a,c=run(t/'raster',old,now,{'status':'stable','coverageCells':5});assert a==['retrieve','pair'],(a,c)
    a,c=run(t/'epoch',old,{**now,'width':720,'height':1280,'captureClock':{'streamEpoch':'new'}},{'status':'stable','coverageCells':5});assert a==['retrieve','pair']
    a,c=run(t/'featureless',old,now,{'status':'insufficient features','matches':0});assert a==['retrieve']
    a,c=run(t/'wrong',dict(old,sourceId='other'),now,{'status':'stable','coverageCells':5});assert a==[]
    a,c=run(t/'same',old,{**now,'width':720,'height':1280},{'status':'stable','coverageCells':5});assert a==['pair','pair']
    a,c=run(t/'moved',old,{**now,'width':720,'height':1280},{'status':'moved'});assert a==['retrieve','retrieve']
    a,c=run(t/'accepted',old,now,{'status':'stable','coverageCells':5},registered=True);assert a==[]
print('exact installed coordinator main PASS: fresh raster/epoch rerank once then pair; featureless no repeated rank; wrong source ignored; old stable/moved behavior; accepted bytes unchanged')
