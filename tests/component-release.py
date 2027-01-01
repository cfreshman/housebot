"""Use temporary source, a read-only provider junction and an idle generated process."""
from pathlib import Path
import hashlib,json,os,sys,subprocess,tempfile,time,shutil
import psutil

source=Path(__file__).resolve().parents[1]
def sha(b):return hashlib.sha256(b).hexdigest()
def write(file,data):
    file.parent.mkdir(parents=True,exist_ok=True)
    file.write_bytes(data)
def save(file,obj):write(file,json.dumps(obj).encode())
def read(file):return json.loads(file.read_bytes())
def run(*args,ok=True):
    p=subprocess.run([sys.executable,'-B',str(repo/'tools/component-release.py'),*args,
                      '--stage',str(stage),'--home',str(legacy),'--wait','1.6'],
                     capture_output=True,timeout=45,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
    if ok and p.returncode:raise RuntimeError(p.stderr[-750:])
    if not ok and not p.returncode:raise RuntimeError('Expected refusal')
    return p.stdout
def plan(*names):return json.loads(run('plan',*names))['plan']
def wait_for(path,text):
    for _ in range(60):
        if path.exists() and path.read_text()==text:return
        time.sleep(.1)
    raise ValueError('Missing worker receipt')
if sys.platform!='win32' or sys.prefix==sys.base_prefix:raise SystemExit('Run with a Windows virtual environment and psutil')
with tempfile.TemporaryDirectory(prefix='hb-component-') as tmp:
    root=Path(tmp).resolve()
    repo=root/'source'
    stage=root/'private/build'
    home=stage/'housebot'
    legacy=root/'original'
    receipt=stage/'assembly.json'
    original=legacy/'research/khronos-native-provider'
    link=home/'research/khronos-native-provider'
    for short in ['tools/assemble.py','tools/installed_inputs.py','tools/installation_layout.py',
                  'tools/component-release.py','tools/worker-route.py','src/housebot/runtime/perception_scheduler.py']:
        write(repo/short,(source/short).read_bytes())
    layout={};files={};external={}
    def module(rel,old,new,ext=False):
        k='H/'+rel
        old=old.encode()
        write(legacy/rel,old)
        if not ext:write(home/rel,old)
        (external if ext else files)[k]=sha(old)
        file='modules/'+rel
        write(repo/file,new.encode())
        layout[k]=dict(file=file,sha=sha(old))
    prefix='research/room-capture-index-20261231/'
    watched=prefix+'sfm_watch.py'
    initial="import pathlib,time,sys\npathlib.Path(sys.argv[1]).write_text('old')\nwhile True:time.sleep(.2)\n"
    module(watched,initial,initial.replace("'old'","'updated'"))
    code="provider=H/'research/khronos-native-provider'\nconfig=provider/'provider.json'\nprovider=H/'research/khronos-native-provider'\n"
    module(prefix+'current_mapping_pipeline.py',code,code)
    for n in ['prepare_mesh_composition.py','prepare_native_job.py','run_job_change.py','native_change_candidate.py']:
        module('research/khronos-native-provider/'+n,'version=1\n','version=2\n',True)
    viewer='src/housebot/interfaces/splat-viewer/room-viewer.mjs'
    module(viewer,"export const mode='default'","export const mode='optional'")
    cjs='T/HousebotConversation/sensory-tools.cjs' 
    cjsFile=stage/'turtle-hares'/cjs[2:]
    priorCjs=b'module.exports={version:1}\n'
    write(cjsFile,priorCjs)
    layout[cjs]=dict(file='modules/intelligence/sensory-tools.cjs',sha=sha(priorCjs))
    files[cjs]=sha(priorCjs)
    write(repo/layout[cjs]['file'],b'module.exports={version:2}\n')
    addition='H/'+prefix+'weekly_map_archive.py'
    additionFile=home/addition[2:]
    authority='H/'+prefix+'current_map_authority.py'
    authorityFile=home/authority[2:]
    nextCjs='T/HousebotConversation/new-provider.cjs'
    nextCjsFile=stage/'turtle-hares'/nextCjs[2:]
    extra={addition:'modules/mapping/weekly_map_archive.py',authority:'modules/mapping/current_map_authority.py',nextCjs:'modules/intelligence/new-provider.cjs'}
    for k,path in extra.items():write(repo/path,b'module.exports=1\n' if k==nextCjs else b'version=1\n')
    save(repo/'modules/additions.json',extra)
    broker='H/research/compile-pause-ingress/raw-snapshot-broker.py'
    real=legacy/'research/compile-pause-reference/raw-snapshot-broker.py'
    script='import pathlib,sys,time\nroot=pathlib.Path("'+legacy.as_posix()+'");state=root/"state"\npathlib.Path(sys.argv[2]).write_text("old")\nwhile True:time.sleep(.25)\n'
    place=home/broker[2:]
    raw=script.encode()
    write(real,raw)
    initialBroker=script.replace('root=pathlib.Path("'+legacy.as_posix()+'")','root=pathlib.Path(__file__).resolve().parents[2]').encode()
    write(place,initialBroker)
    files[broker]=sha(initialBroker)
    template='modules/sensors/ingress/raw-snapshot-broker.py.in'
    layout[broker]=dict(file=template,sha=sha(raw),bindings=[dict(key='root',start=script.index(legacy.as_posix()),length=len(legacy.as_posix()),kind='root-home-slash')])
    write(repo/template,script.replace(legacy.as_posix(),'__HB_root__').replace('"old"','"changed"').encode())
    offload='research/native-camera-stage/automatic_offload_coordinator.py'
    cameraSource='from pathlib import Path\nROOT=Path(__file__).parent;STATE=ROOT.parents[1]/"state";BUNDLES=ROOT/"offload-bundles"\ndef run(name):return str(ROOT/name)\n'
    cameraTarget=cameraSource.replace('ROOT=Path(__file__).parent;', 'INSTALL=Path(__file__).parent;ROOT=Path('+repr((legacy/'research/native-camera-stage').as_posix())+');').replace('str(ROOT/name)','str(INSTALL/name)')
    module(offload,cameraSource,cameraSource+'# reviewed addition\n')
    write(home/offload,cameraTarget.encode())
    files['H/'+offload]=sha((home/offload).read_bytes())
    save(repo/'modules/layout.json',layout)
    save(repo/'modules/links.json',{})
    save(receipt,dict(files=files,external=external,existingPaths=True,unbound=[],windowsAdapters={broker:sha(raw),'H/'+offload:sha((legacy/offload).read_bytes())}))
    record=stage.parent/'routes/1.json'
    ready=root/'ready.txt'
    argv=[sys.executable,'-B',str(home/watched),str(ready)]
    # Create only a test-owned temporary junction. No deployment path is supplied.
    q=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
       'New-Item -ItemType Junction -Path $env:HB_TEST_LINK -Target $env:HB_TEST_ORIGINAL | Out-Null'],
       env=dict(os.environ,HB_TEST_LINK=str(link),HB_TEST_ORIGINAL=str(original)),creationflags=subprocess.CREATE_NO_WINDOW,check=True)
    assert link.is_junction() and link.resolve()==original
    brokers=[]
    child=subprocess.Popen(argv,creationflags=subprocess.CREATE_NO_WINDOW,cwd=home)
    try:
        wait_for(ready,'old')
        p=psutil.Process(child.pid)
        save(record,dict(active=p.pid,created=p.create_time(),key='H/'+watched,slot=2,original=str(legacy/watched),
                         target=str(home/watched),old=1,mode='assembled',exe=p.exe(),args=argv,cwd=str(home),priority=int(p.nice())))
        for number in (2,3):
            marker=root/f'broker-{number}.txt'
            cmd=[sys.executable,'-B',str(place),str(number),str(marker)]
            start=subprocess.Popen(cmd,creationflags=subprocess.CREATE_NO_WINDOW,cwd=home)
            workers=stage.parent/f'routes/{number}.json'
            brokers.append((workers,start,marker))
            wait_for(marker,'old')
            owner=psutil.Process(start.pid)
            save(workers,dict(active=start.pid,created=owner.create_time(),key=broker,slot=2,original=str(real),
                target=str(place),old=number,mode='assembled',exe=owner.exe(),args=cmd,cwd=str(home),priority=int(owner.nice())))
        m=plan('automatic_offload_coordinator.py')
        assert read(stage.parent/'component-releases'/m/'plan.json')['workers']==[]
        run('apply','--id',m)
        assert (home/offload).read_text()==cameraTarget+'# reviewed addition\n'
        assert (legacy/offload).read_text()==cameraSource and read(record)['active']==p.pid
        run('rollback','--id',m)
        assert (home/offload).read_text()==cameraTarget
        print('PASS camera helper split, retained state and bundles, no task or worker restart, exact rollback',flush=True)
        m=plan(broker)
        release=stage.parent/'component-releases'/m
        assert set(read(release/'plan.json')['workers'])=={'2','3'}
        run('apply','--id',m)
        assert b'__file__' in place.read_bytes() and b'__HB_' not in place.read_bytes()
        for route,_,marker in brokers:
            wait_for(marker,'changed')
            assert read(route)['mode']=='assembled'
        run('rollback','--id',m)
        for route,_,marker in brokers:
            wait_for(marker,'old')
            assert read(route)['mode']=='assembled'
        assert place.read_bytes()==initialBroker and real.read_bytes()==raw
        assert read(record)['active']==p.pid
        print('PASS raw adapter, two independent owned routes, unchanged source, exact rollback and untouched unrelated worker',flush=True)
        m=plan('H/'+viewer)
        run('apply','--id',m)
        assert (home/viewer).read_text()=="export const mode='optional'"
        assert (legacy/viewer).read_text()=="export const mode='default'"
        run('rollback','--id',m)
        assert (home/viewer).read_text()=="export const mode='default'" and read(record)['active']==p.pid
        print('PASS Station JavaScript replacement and rollback, no change to launchers or original source',flush=True)
        m=plan(cjs,addition,authority,nextCjs)
        run('apply','--id',m)
        assert additionFile.is_file() and authorityFile.is_file() and nextCjsFile.is_file()
        assert read(receipt)['files'][addition]==sha(additionFile.read_bytes())
        assert subprocess.check_output(['node','-p','require(process.argv[1]).version',str(cjsFile)],text=True).strip()=='2'
        additionFile.write_bytes(b'other edit')
        run('rollback','--id',m,ok=False)
        assert additionFile.read_bytes()==b'other edit' and nextCjsFile.is_file()
        additionFile.write_bytes(b'version=1\n')
        run('rollback','--id',m)
        assert not additionFile.exists() and not authorityFile.exists() and not nextCjsFile.exists()
        assert cjsFile.read_bytes()==priorCjs and addition not in read(receipt)['files']
        assert read(record)['active']==p.pid
        print('PASS two new Python files, new and existing CommonJS, guarded rollback and independent process retained',flush=True)
        write(repo/extra[nextCjs],b'module.exports=)\n')
        run('plan',nextCjs,ok=False)
        assert not nextCjsFile.exists()
        print('PASS invalid CommonJS rejected before install',flush=True)
        m=plan('prepare_mesh_composition.py')
        run('apply','--id',m)
        assert read(record)['active']==p.pid
        assert (home/'research/khronos-native-code/prepare_mesh_composition.py').read_text()=='version=2\n'
        assert (original/'prepare_mesh_composition.py').read_text()=='version=1\n'
        run('rollback','--id',m)
        print('PASS on-demand release, no watcher interrupted, original link untouched',flush=True)
        m=plan('run_job_change.py','sfm_watch.py')
        run('apply','--id',m)
        wait_for(ready,'updated')
        assert read(record)['active']!=p.pid and read(record)['mode']=='assembled'
        assert 'khronos-native-code' in (home/prefix/'current_mapping_pipeline.py').read_text()
        assert 'khronos-native-provider/provider.json' in (home/prefix/'current_mapping_pipeline.py').read_text()
        run('rollback','--id',m)
        wait_for(ready,'old')
        assert (home/prefix/'current_mapping_pipeline.py').read_text()==code
        print('PASS scoped watcher replacement, original native descriptor and rollback',flush=True)
        fail=repo/'modules'/watched
        fail.write_text("raise RuntimeError('test startup failure')\n")
        m=plan('sfm_watch.py')
        run('apply','--id',m,ok=False)
        assert read(record)['mode']=='assembled' and psutil.pid_exists(read(record)['active'])
        assert (home/watched).read_text()==initial
        assert link.is_junction() and link.resolve()==original
        print('PASS failed launch automatically restores code, receipt and worker')
    finally:
        for route,proc,_ in brokers:
            if route.exists():
                doc=read(route)
                if psutil.pid_exists(doc['active']):
                    owner=psutil.Process(doc['active'])
                    if owner.create_time()==doc['created'] and owner.cmdline()[2]==str(place):
                        for c in owner.children():c.terminate()
                        owner.wait(timeout=5)
            if proc.poll() is None:proc.terminate();proc.wait(timeout=5)
        if record.exists():
            r=read(record)
            if psutil.pid_exists(r['active']):
                p=psutil.Process(r['active'])
                if p.create_time()==r['created'] and p.cmdline()[2]==str(home/watched):
                    for worker in p.children():worker.terminate()
                    p.wait(timeout=5)
        if child.poll() is None:child.terminate();child.wait(timeout=5)
        if link.is_junction() and link.resolve()==original:link.rmdir()
