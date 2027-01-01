"""Disposable exact two-module guest metadata release. No network, publisher, registry or real grant."""
from pathlib import Path
import tempfile,json,sys,os,hashlib,subprocess,time,psutil,shutil

repo=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='hb-clock-test-') as temp:
    d=Path(temp).resolve()
    code=d/'checkout'
    prior=d/'original'
    stage=d/'private/build'
    rel=Path('research/spectate/guest-full-stage')
    name='owner-livekit-runtime.candidate.mjs'
    extra='guest-publishing-support.mjs'
    extraKey='H/'+(rel/extra).as_posix()
    key='H/'+(rel/name).as_posix()
    entry='guest-read-worker.livekit-integration.candidate.mjs'
    original=prior/rel
    launch=stage/'housebot'/rel
    src=code/'modules/guest/spectate/guest-full-stage'/name
    extraSrc=src.parent/extra
    sha=lambda b:hashlib.sha256(b).hexdigest()
    def write(file,data):
        file.parent.mkdir(parents=True,exist_ok=True)
        file.write_bytes(data.encode('utf8') if isinstance(data,str) else data)
    def put(file,obj):write(file,json.dumps(obj))
    for filename in ('tools/assemble.py','tools/installed_inputs.py','tools/installation_layout.py','tools/component-release.py',
                     'tools/guest-route.ps1','src/housebot/runtime/perception_scheduler.py'):
        write(code/filename,(repo/filename).read_bytes())
    before=b"export const previous=true\n"
    after=b"export const previous=false\n"
    marker=original/'guest-read-worker.pid'
    worker="""import * as version from './owner-livekit-runtime.candidate.mjs'
import * as extra from './guest-publishing-support.mjs'
if(version.previous!==extra.previous||version.noStart)process.exit(2)
console.log(JSON.stringify({phase:'owner-poll-ready',version:version.previous}))
setInterval(()=>{},2000)
"""
    for base in (original,launch):
        write(base/entry,worker)
        write(base/name,before)
        write(base/extra,before)
        write(base/'unrelated.mjs','export const unaffected=true')
        write(base/'guest-native-source-routes.json','{}')
    write(src,after)
    write(extraSrc,after)
    put(code/'modules/links.json',{})
    put(code/'modules/layout.json',{key:dict(sha=sha(before),file=src.relative_to(code).as_posix()),extraKey:dict(sha=sha(before),file=extraSrc.relative_to(code).as_posix())})
    receipt=stage/'assembly.json'
    put(receipt,dict(files={key:sha(before),extraKey:sha(before)},existingPaths=True,unbound=[]))
    cmd=[sys.executable,'-B',str(code/'tools/component-release.py')]
    def run(*args,ok=True):
        p=subprocess.run(cmd+list(args)+['--stage',str(stage),'--home',str(prior)],capture_output=True,text=True,
                         creationflags=subprocess.CREATE_NO_WINDOW,timeout=105)
        if ok and p.returncode:raise RuntimeError(p.stderr[-960:])
        if not ok and not p.returncode:raise RuntimeError('Unexpected release')
        return p.stdout
    def check(expected):
        n=int(marker.read_text())
        proc=psutil.Process(n)
        assert Path(proc.cmdline()[1])==launch/entry
        assert (launch/name).read_bytes()==expected
        assert json.loads(receipt.read_bytes())['files'][key]==sha(expected)
        assert (original/name).read_bytes()==before
        assert (launch/extra).read_bytes()==expected
        assert json.loads(receipt.read_bytes())['files'][extraKey]==sha(expected)
        assert (original/extra).read_bytes()==before
        assert (launch/'unrelated.mjs').read_text()=='export const unaffected=true'
        assert unrelated.poll() is None and psutil.Process(unrelated.pid).create_time()==unrelatedIdentity
        return n
    unrelatedEntry=d/'unrelated-worker.mjs'
    write(unrelatedEntry,'setInterval(()=>{},2000)')
    unrelated=subprocess.Popen([shutil.which('node'),str(unrelatedEntry)],creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL)
    unrelatedIdentity=psutil.Process(unrelated.pid).create_time()
    active=subprocess.Popen([shutil.which('node'),str(launch/entry),'--approved-fixture-real-guest-test','--approved-owner-livekit-camera'],
                       cwd=launch,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL)
    write(marker,str(active.pid))
    try:
        run('plan',key,ok=False)
        plan=json.loads(run('plan',key,extraKey))
        assert set(plan['files'])=={key,extraKey} and not plan['workerReceipts'] and plan['guestDimensions']
        ident=plan['plan']
        assert check(before)==active.pid
        print('PASS inspection of disposable guest without interruption',flush=True)
        run('apply','--id',ident)
        second=check(after);assert second!=active.pid
        print('PASS scoped ESM with the real lifecycle helper and new poll receipt',flush=True)
        run('rollback','--id',ident)
        assert check(before)!=second
        print('PASS exact rollback and ready worker with original module',flush=True)
        write(src,'export const previous=false;export const noStart=true\n')
        failed=json.loads(run('plan',key,extraKey))['plan']
        run('apply','--id',failed,ok=False)
        check(before)
        assert (stage.parent/'component-releases'/failed/'active-transaction/guest.recovered.json').is_file()
        print('PASS failed activation restores prior worker and bytes')
    finally:
        if unrelated.poll() is None:unrelated.terminate();unrelated.wait(10)
        for proc in psutil.process_iter(['name']):
            if proc.info['name']!='node.exe':continue
            try:
                parameters=proc.cmdline()
                if len(parameters)>1 and Path(parameters[1])==launch/entry:
                    proc.terminate();proc.wait(10)
            except (psutil.NoSuchProcess,psutil.AccessDenied):pass
