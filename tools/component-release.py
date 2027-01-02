"""Stage, activate and restore Python and CommonJS updates on a private assembly.

Immutable provider directories are inputs only. Khronos Python code lives in
a sibling directory while its installed configuration and binaries stay put.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid
from assemble import ROOT,ROOTS,load
import workspace_release_transaction as workspace_release
from installed_inputs import original,RAW_BROKER,broker_paths,OFFLOAD,offload_paths

GUEST_CLOCK='H/research/spectate/guest-full-stage/native-clock-source.candidate.mjs'
GUEST_ENTRY='H/research/spectate/guest-full-stage/guest-read-worker.livekit-integration.candidate.mjs'
GUEST_CATALOG={GUEST_ENTRY,'H/research/spectate/guest-full-stage/registered-camera-snapshot.mjs','H/research/housebot-app-stage/housebot-pairing.mjs'}
GUEST_DIMENSIONS={'H/research/spectate/guest-full-stage/owner-livekit-runtime.candidate.mjs','H/research/spectate/guest-full-stage/guest-publishing-support.mjs'}
SHARED_MAP={'H/research/guest-progressive-map-stage/real-reader.progressive-candidate.mjs','H/research/spectate/guest-full-stage/real-reader.progressive-candidate.mjs'}
OWNER_PAIRING={'H/research/housebot-app-stage/housebot-pairing.mjs','H/research/housebot-app-stage/publisher-entry.mjs'}
OWNER_GUEST_FEED=OWNER_PAIRING|{'H/research/housebot-app-stage/guest-owner-requester.mjs'}
OWNER_GUEST_PERMISSIONS=OWNER_GUEST_FEED-OWNER_PAIRING
OWNER_GUEST_ANNOUNCEMENTS=OWNER_GUEST_PERMISSIONS|{'H/research/housebot-app-stage/publisher-entry.mjs'}
GUEST_PRESENTATION={'H/research/spectate/guest-full-stage/guest-read-worker.livekit-integration.candidate.mjs'}
OWNER_HOME_MUSIC={'H/research/housebot-app-stage/publisher-entry.mjs','H/research/housebot-app-stage/home-music-provider.mjs'}
OWNER_HOME_HELPER={'H/research/housebot-app-stage/home-music-provider.mjs'}
OWNER_CAPTURE={'H/research/housebot-app-stage/room-capture-store.mjs','H/research/housebot-app-stage/room-capture-partial.mjs'}
OWNER_SENSOR_SETTINGS={'H/research/housebot-app-stage/sensor-names.mjs'}
AEC_RATE={'T/messages/wake_word.py','T/work/aec_multireference_intercom_integrated_candidate.py','T/work/qualified_reference_rate.py'}
REUSE_STREAM={'T/Housebot/intercom/intercom_ambient_denoise_candidate.py','T/Housebot/intercom/intercom_host_pcm_lane_integrated_candidate.py','T/Housebot/intercom/reuse_streaming_enhancer.py','T/Housebot/intercom/selective_intercom_aec_candidate.py'}
VIEWER='H/src/housebot/interfaces/splat-viewer/'
K='H/research/khronos-native-provider/'
INDEX='H/research/room-capture-index-20261231/current_mapping_pipeline.py'
READER='H/research/room-capture-index-20261231/sfm_watch.py'
MAPPING={'run_job_change.py','prepare_native_job.py','native_change_candidate.py'}
digest=lambda b:hashlib.sha256(b).hexdigest()
def encode(x):return (json.dumps(x,indent=2,ensure_ascii=False)+'\n').encode()
def read(p):return json.loads(p.read_bytes())
def check(p,expected):
    if (digest(p.read_bytes()) if p.is_file() else None)!=expected:raise ValueError('Changed since plan: '+p.name)
def atomic(p,data):
    p.parent.mkdir(exist_ok=True,parents=True)
    fd,tmp=tempfile.mkstemp(prefix='.component-',dir=p.parent)
    with os.fdopen(fd,'wb') as out:
        out.write(data);out.flush();os.fsync(out.fileno())
    os.replace(tmp,p)
def local(root,rel):
    p=root/rel
    if not rel or '..' in Path(rel).parts or '\\' in rel or ':' in rel or Path(rel).is_absolute():
        raise ValueError('Expected a local relative path')
    for part in [p,*p.parents]:
        if part==root:break
        if part.is_symlink() or getattr(part,'is_junction',lambda:False)():raise ValueError('Linked path is read-only: '+part.name)
    if p.resolve()!=p or not p.is_relative_to(root):raise ValueError('Use ordinary files under the private release')
    if p.exists() and (not p.is_file() or p.stat().st_nlink!=1):raise ValueError('Shared asset is read-only')
    return p
def mapping_adapter(data):
    s=data.decode('utf8')
    # Reuse the provider algorithms and original native descriptor. Only the code moves.
    old="provider=H/'research/khronos-native-provider'"
    if s.count(old)!=2:raise ValueError('Review Khronos paths in the updated mapping pipeline')
    s=s.replace(old,"provider=H/'research/khronos-native-code'")
    s=s.replace("provider/'provider.json'","H/'research/khronos-native-provider/provider.json'")
    return s.encode()
def select(key):
    key=key.replace('\\','/')
    matches=[k for k,v in layout.items() if k==key or v['file']==key or k.endswith('/'+key)]
    if key in layout:return key
    if len(matches)!=1:raise ValueError('Use the exact H/ path for '+key)
    return matches[0]
def viewerSyntax(data,key):
    text=data.decode('utf-8-sig')
    if key.endswith('.html'):
        parts=re.findall(r'<script([^>]*)>(.*?)</script>',text,re.I|re.S)
        if not parts:raise ValueError('No viewer entry script')
    else:parts=[('type="module"',text)]
    for options,body in parts:
        if 'importmap' in options:json.loads(body);continue
        if not body.strip() or 'application/json' in options:continue
        subprocess.run(['node','--input-type='+('module' if 'module' in options else 'commonjs'),'--check'],
                       input=body.encode(),check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
def syntax(data,key):
    if key in workspace_release.LIGHT_SCOPE and key.endswith('.py'):compile(data,key,'exec');return
    if key in workspace_release.SCOPE|workspace_release.SCORE_RETIRE_SCOPE|workspace_release.JARVIS_OWNER_CONTEXT_SCOPE|workspace_release.LIGHT_SCOPE:
        subprocess.run(['node','--input-type='+('commonjs' if key.endswith('.cjs') else 'module'),'--check'],input=data,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0));return
    if key in AEC_RATE|REUSE_STREAM:compile(data,key,'exec');return
    if key in GUEST_CATALOG or key==GUEST_CLOCK or key in GUEST_DIMENSIONS or key in SHARED_MAP or key in OWNER_PAIRING or key in OWNER_HOME_MUSIC or key in OWNER_CAPTURE or key in OWNER_SENSOR_SETTINGS or key in OWNER_GUEST_FEED or key in GUEST_PRESENTATION:
        subprocess.run(['node','--input-type=module','--check'],input=data,check=True,
                       creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return
    if key.startswith(VIEWER) and key.endswith(('.mjs','.html')):return viewerSyntax(data,key)
    if key.startswith('H/') and key.endswith('.py'):
        compile(data,key,'exec')
    elif key.startswith('T/') and key.endswith('.cjs'):
        subprocess.run(['node','--input-type=commonjs','--check'],input=data,check=True,
                       creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    else:raise ValueError('Expected an H/ Python or T/ CommonJS module')
def destination(k,relative):
    return local(stage,ROOTS[k[0]]+'/'+relative)
def render(key):
    row=layout[key]
    file=local(ROOT,row['file'])
    data=file.read_bytes()
    if row.get('bindings'):
        _,raw=original({'H':args.home.resolve(),'T':(args.platform or args.home.parent/'turtle-hares').resolve()},key,row)
        prior=raw.decode('utf-8-sig');source=data.decode('utf8')
        for b in row['bindings']:
            start=b['start'];token='__HB_'+b['key']+'__'
            source=source.replace(token,prior[start:start+b['length']])
        if '__HB_' in source:raise ValueError('Unknown binding in '+key)
        data=source.encode()
    if key==RAW_BROKER:data=broker_paths(data,args.home.resolve())
    if key==OFFLOAD:data=offload_paths(data,args.home.resolve())
    if key==INDEX and route_khronos:data=mapping_adapter(data)
    if key==K+'run-admitted-strict90-composition.py':
        text=data.decode('utf8')
        text=text.replace('P=H/"research/khronos-native-provider"',
          'NATIVE=pathlib.Path(__file__).resolve().parent.parent/"khronos-native-provider"\nP=pathlib.Path(__file__).resolve().parent')
        text=text.replace('P/"mesh-composition-provider.json"','NATIVE/"mesh-composition-provider.json"')
        text=text.replace('P/"mesh-deps"','NATIVE/"mesh-deps"')
        data=text.encode()
    syntax(data,key)
    return data,digest(file.read_bytes())
def resolve_worker(identifier):
    options=[p for p in routes.glob('*.json') if p.stem.isdecimal() and
        (p.stem==identifier or read(p)['key']==identifier or Path(read(p)['key']).name==identifier)]
    if len(options)!=1:raise ValueError('Use an exact route key or original receipt number for '+identifier)
    row=read(options[0])
    if row['mode']!='assembled':raise ValueError('Check current worker ownership first')
    return options[0].stem
def worker(mode,number):
    cmd=[sys.executable,'-B',str(ROOT/'tools/worker-route.py'),mode,'--stage',str(stage),'--home',str(args.home.resolve()),'--pid',number,'--wait',str(args.wait)]
    subprocess.run(cmd,check=True,stdout=sys.stderr,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
def guest(operation,folder=None,expected=None,program_hash=None):
    cmd=['pwsh.exe','-NoProfile','-NonInteractive','-File',str(ROOT/'tools/guest-route.ps1'),
         '-Installation',str(stage),'-ExistingHome',str(args.home.resolve()),'-Backup',str(folder or stage.parent),'-Mode',operation]
    if expected:cmd+=['-ExpectedPid',str(expected)]
    if program_hash:cmd+=['-ExpectedProgramHash',program_hash]
    # On Windows a detached long-lived child may inherit the reader of a
    # pipe opened by PowerShell. Use a private file so success depends only
    # on the launcher and its explicit ready receipt, never on child exit.
    with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
        run=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=out,stderr=err,
                           creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if run.returncode:
            err.seek(0)
            raise RuntimeError(err.read().decode('utf-8-sig',errors='replace')[-520:])
        out.seek(0)
        return json.loads(out.read().decode('utf-8-sig'))
def owner_refresh(operation,folder=None,expected=None):
    cmd=['pwsh.exe','-NoProfile','-NonInteractive','-File',str(ROOT/'tools/owner-publisher-refresh.ps1'),
         '-Installation',str(stage),'-ExistingHome',str(args.home.resolve()),'-ExistingPlatform',str((args.platform or args.home.parent/'turtle-hares').resolve()),'-Backup',str(folder or stage.parent),'-Mode',operation]
    if expected:cmd+=['-ExpectedPid',str(expected)]
    with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
        run=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=out,stderr=err,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if run.returncode:
            err.seek(0);raise RuntimeError(err.read().decode('utf-8-sig',errors='replace')[-520:])
        out.seek(0);return json.loads(out.read().decode('utf-8-sig'))
def workspace_syntax(change):
    key,data=change
    if key in workspace_release.LIGHT_SCOPE and key.endswith('.py'):compile(data,key,'exec');return
    subprocess.run(['node','--input-type='+('commonjs' if key.endswith('.cjs') else 'module'),'--check'],input=data,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
def receiver_refresh(operation,folder=None,expected=None):
    cmd=['pwsh.exe','-NoProfile','-NonInteractive','-File',str(ROOT/'tools/harness-receiver-refresh.ps1'),'-Installation',str(stage),'-ExistingHome',str(args.home.resolve()),'-ExistingPlatform',str((args.platform or args.home.parent/'turtle-hares').resolve()),'-Backup',str(folder or stage.parent),'-Mode',operation]
    if expected:cmd+=['-ExpectedPid',str(expected)]
    run=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if run.returncode:raise RuntimeError('Receiver lifecycle check unavailable')
    return json.loads(run.stdout.decode('utf-8-sig'))
class WorkspaceOwners:
    def __init__(self,folder):self.folder=folder
    def inspect(self,name):return (receiver_refresh if name=='receiver' else owner_refresh)('Inspect')
    def idle(self):return receiver_refresh('Idle').get('idle') is True
    def drain(self,name,expected):return (receiver_refresh if name=='receiver' else owner_refresh)('Drain',self.folder,expected['pid'])
    def resume(self,name,expected):
        method=receiver_refresh if name=='receiver' else owner_refresh
        method('Resume',self.folder)
        return method('Inspect')
    def ready(self,name,expected):
        if self.inspect(name)!=expected:raise ValueError('Workspace owner readiness changed')
def plan_workspace(chosen):
    if args.owner:raise ValueError('Workspace scope owns its exact receiver and publisher')
    folder=private/uuid.uuid4().hex
    owners=WorkspaceOwners(folder)
    bodies={};sources={}
    for key in sorted(chosen):
        body,sha=render(key);workspace_syntax((key,body));bodies[key]=body;sources[key]={'source':layout[key]['file'],'sourceSha':sha}
    receipts={name:owners.inspect(name) for name in workspace_release.owner_names(chosen)}
    if args.action=='plan':workspace_release.prepare(stage,folder,bodies,receipts,source_info=sources)
    print(json.dumps({'plan':folder.name if args.action=='plan' else None,'files':sorted(bodies),'owners':receipts,'writesToOriginal':False,'workspace':True},indent=2))
def plan():
    global route_khronos
    chosen={select(s) for s in args.modules}
    if chosen in (workspace_release.SCOPE,workspace_release.SCORE_RETIRE_SCOPE,workspace_release.JARVIS_OWNER_CONTEXT_SCOPE,workspace_release.LIGHT_SCOPE):return plan_workspace(chosen)
    if chosen & workspace_release.SCORE_RETIRE_SCOPE:raise ValueError('Release only the exact desktop score component separately')
    if chosen & workspace_release.JARVIS_OWNER_CONTEXT_SCOPE:raise ValueError('Release exactly the three Jarvis owner context modules together')
    catalog=chosen==GUEST_CATALOG
    if chosen & (GUEST_CATALOG-OWNER_PAIRING) and not catalog and chosen!=GUEST_PRESENTATION:raise ValueError('Release exact guest camera catalog scope together')
    if catalog and args.owner:raise ValueError('Guest catalog owns only the guest reader lifecycle')
    if GUEST_CLOCK in chosen and (len(chosen)!=1 or args.owner):raise ValueError('Release the one guest clock module separately')
    if chosen & GUEST_DIMENSIONS and (chosen!=GUEST_DIMENSIONS or args.owner):raise ValueError('Release exactly both guest dimensions modules together')
    if chosen & SHARED_MAP and (chosen!=SHARED_MAP or args.owner):raise ValueError('Release both mapped copies of the shared map reader together')
    if chosen & GUEST_PRESENTATION and (chosen!=GUEST_PRESENTATION or args.owner):raise ValueError("Release exactly the guest presentation worker separately")
    if chosen & (OWNER_GUEST_FEED-OWNER_PAIRING) and (chosen not in (OWNER_GUEST_FEED,OWNER_GUEST_PERMISSIONS,OWNER_GUEST_ANNOUNCEMENTS) or args.owner):raise ValueError("Release exactly the owner guest feed modules together")
    if chosen & OWNER_HOME_MUSIC and chosen not in (OWNER_PAIRING,OWNER_GUEST_FEED,OWNER_GUEST_ANNOUNCEMENTS) and (chosen not in (OWNER_HOME_MUSIC,OWNER_HOME_HELPER) or args.owner):raise ValueError('Release exactly the owner Home pair or its mapped helper separately')
    if chosen & OWNER_PAIRING and not catalog and chosen not in (OWNER_HOME_MUSIC,OWNER_GUEST_FEED,OWNER_GUEST_ANNOUNCEMENTS) and (chosen!=OWNER_PAIRING or args.owner):raise ValueError('Release exactly the two owner pairing modules together')
    if chosen & OWNER_CAPTURE and (chosen!=OWNER_CAPTURE or args.owner):raise ValueError('Release exactly the two owner capture modules together')
    if chosen & OWNER_SENSOR_SETTINGS and (chosen!=OWNER_SENSOR_SETTINGS or args.owner):raise ValueError('Release exactly the owner sensor settings module separately')
    if chosen & AEC_RATE and (chosen!=AEC_RATE or args.owner):raise ValueError('Release exactly the reviewed native reference-rate AEC Python scope')
    if chosen & REUSE_STREAM and (chosen!=REUSE_STREAM or args.owner):raise ValueError('Release exactly all four reviewed RE-USE post-AEC modules')
    if not chosen:raise ValueError('Choose one or more canonical Python modules')
    for k in chosen:
        if not (k in AEC_RATE|REUSE_STREAM or k in GUEST_CATALOG or k==GUEST_CLOCK or k in GUEST_DIMENSIONS or k in SHARED_MAP or k in OWNER_PAIRING or k in OWNER_HOME_MUSIC or k in OWNER_CAPTURE or k in OWNER_SENSOR_SETTINGS or k in OWNER_GUEST_FEED or k in GUEST_PRESENTATION or (k.startswith(VIEWER) and k.endswith(('.mjs','.html'))) or (k.startswith('H/') and k.endswith('.py')) or (k.startswith('T/') and k.endswith('.cjs'))):
            raise ValueError('Use mapped H/ Python, H/ viewer or T/ CommonJS modules')
    route_khronos=bool(current.get('componentPaths',{}).get(K+'run_job_change.py')) or any(k.startswith(K) and Path(k).name in MAPPING for k in chosen)
    if route_khronos and (any(k.startswith(K) and Path(k).name in MAPPING for k in chosen) or INDEX in chosen):
        chosen.update([K+name for name in MAPPING]);chosen.add(INDEX)
    if K+'run-admitted-strict90-composition.py' in chosen:
        chosen.update([K+'prepare_mesh_composition.py',K+'run_mesh_composition.py'])
    result={'id':uuid.uuid4().hex,'baseline':digest(manifest.read_bytes()),'files':{},'workers':[]}
    jobs={resolve_worker(w) for w in args.owner}
    for f in routes.glob('*.json'):
        if f.stem.isdecimal() and read(f).get('key') in chosen:jobs.add(f.stem)
    data={}
    for k in sorted(chosen):
        original_path=k[2:]
        if k.startswith(K):
            relative='research/khronos-native-code/'+Path(k).name
        elif k in current.get('external',{}):
            raise ValueError('No writable source mount for '+k)
        else:relative=original_path
        dst=destination(k,relative)
        previous=current.get('componentPaths',{}).get(k)
        expected=previous['sha'] if previous else (None if k.startswith(K) else current['files'].get(k))
        check(dst,expected)
        if k in current.get('windowsAdapters',{}) and not previous and k not in (RAW_BROKER,OFFLOAD):
            raise ValueError('This launcher has a host adapter. Release its provider module or include that adapter in the next assembly.')
        body,canonical=render(k)
        if digest(body)==expected:continue
        before=dst.read_bytes() if expected else None
        data[k]=(body,before)
        result['files'][k]=dict(relative=relative,before=expected,after=digest(body),source=layout[k]['file'],sourceSha=canonical,prior=previous)
    if RAW_BROKER in data and not any(read(routes/f'{w}.json')['key']==RAW_BROKER for w in jobs):
        raise ValueError('No matching active broker routes. Check the assembly owner records.')
    if chosen==SHARED_MAP and any(data.keys() & SHARED_MAP):
        if set(data)!=SHARED_MAP or len({digest(v[0]) for v in data.values()})!=1 or len({result['files'][k]['source'] for k in data})!=1:raise ValueError('Review mapped shared map copies together')
    if not data:
        print('All requested components already match the installation. No restart.');return
    if set(data)&AEC_RATE:
        if set(data)!=AEC_RATE or jobs:raise ValueError('Incorrect reference-rate AEC scope')
        result['aecRate']=True
    if set(data)&REUSE_STREAM:
        if set(data)!=REUSE_STREAM or jobs:raise ValueError('Incorrect RE-USE post-AEC scope')
        result['reuseStream']=True
    if INDEX in data:jobs.add(resolve_worker(READER))
    result['workers']=sorted(jobs)
    if catalog:
        if set(data)!=GUEST_CATALOG or jobs:raise ValueError('Incorrect guest catalog scope')
        result['guestCatalog']=True;result['guest']=guest('Inspect',program_hash=result['files'][GUEST_ENTRY]['before'])
    elif GUEST_CLOCK in data or data.keys() & (SHARED_MAP|GUEST_DIMENSIONS|GUEST_PRESENTATION):result['guest']=guest('Inspect')
    if data.keys() & GUEST_PRESENTATION:
        if set(data)!=GUEST_PRESENTATION or jobs:raise ValueError('Incorrect guest presentation worker scope')
        result['guestPresentation']=True
    if data.keys() & GUEST_DIMENSIONS:
        if set(data)!=GUEST_DIMENSIONS or jobs:raise ValueError('Incorrect guest dimensions scope')
        result['guestDimensions']=True
    if data.keys() & SHARED_MAP:
        if set(data)!=SHARED_MAP or jobs:raise ValueError('Incorrect shared map scope')
        result['sharedMap']=True
        result['ownerPairing']=owner_refresh('Inspect')
    if not catalog and data.keys() & (OWNER_GUEST_FEED|OWNER_HOME_MUSIC|OWNER_CAPTURE|OWNER_SENSOR_SETTINGS):
        if set(data) not in (OWNER_PAIRING,OWNER_GUEST_FEED,OWNER_GUEST_PERMISSIONS,OWNER_GUEST_ANNOUNCEMENTS,OWNER_HOME_MUSIC,OWNER_HOME_HELPER,OWNER_CAPTURE,OWNER_SENSOR_SETTINGS) or jobs:raise ValueError('Incorrect owner publisher scope')
        result['ownerPairing']=owner_refresh('Inspect')
    folder=private/result['id']
    for w in result['workers']:worker('inspect',w)
    if args.action=='plan':
        folder.mkdir(parents=True,exist_ok=False)
        (folder/'assembly.before.json').write_bytes(manifest.read_bytes())
        for k,(body,before) in data.items():
            rel=ROOTS[k[0]]+'/'+result['files'][k]['relative']
            atomic(folder/'next'/rel,body)
            if before is not None:atomic(folder/'prior'/rel,before)
        for w in result['workers']:atomic(folder/'routes.before'/f'{w}.json',(routes/f'{w}.json').read_bytes())
        atomic(folder/'plan.json',encode(result))
    print(json.dumps(dict(plan=result['id'] if args.action=='plan' else None,files=list(data),workerReceipts=result['workers'],guest=result.get('guest'),ownerPairing=bool(result.get('ownerPairing')),sharedMap=bool(result.get('sharedMap')),guestDimensions=bool(result.get('guestDimensions')),writesToOriginal=False),indent=2))
def apply(rollback):
    if not re.fullmatch('[0-9a-f]{32}',args.id or ''):raise ValueError('Use the returned plan id')
    folder=private/args.id
    spec=read(folder/'plan.json')
    if spec['id']!=args.id:raise ValueError('Plan mismatch')
    if set(spec['files']) in (workspace_release.SCOPE,workspace_release.SCORE_RETIRE_SCOPE,workspace_release.JARVIS_OWNER_CONTEXT_SCOPE,workspace_release.LIGHT_SCOPE):
        return workspace_release.execute(stage,folder,WorkspaceOwners(folder),rollback=rollback,syntax=workspace_syntax,source_check=lambda rec:check(local(ROOT,rec['source']),rec['sourceSha']))
    done='restored' if rollback else 'active'
    if (folder/(done+'.json')).exists():raise ValueError('Already '+done)
    if rollback and not (folder/'active.json').exists():raise ValueError('Release is not active')
    catalog=set(spec['files'])==GUEST_CATALOG
    if (set(spec['files'])&(GUEST_CATALOG-OWNER_PAIRING) or spec.get('guestCatalog')) and set(spec['files'])!=GUEST_PRESENTATION and (not catalog or not spec.get('guestCatalog') or spec['workers'] or not spec.get('guest')):raise ValueError('Incorrect guest catalog scope')
    entry_before=spec['files'][GUEST_ENTRY]['after' if rollback else 'before'] if catalog else None
    entry_after=spec['files'][GUEST_ENTRY]['before' if rollback else 'after'] if catalog else None
    if set(spec['files'])&AEC_RATE or spec.get('aecRate'):
        if set(spec['files'])!=AEC_RATE or not spec.get('aecRate') or spec['workers'] or spec.get('guest') or spec.get('ownerPairing'):raise ValueError('Incorrect reviewed reference-rate AEC scope')
    if set(spec['files'])&REUSE_STREAM or spec.get('reuseStream'):
        if set(spec['files'])!=REUSE_STREAM or not spec.get('reuseStream') or spec['workers'] or spec.get('guest') or spec.get('ownerPairing'):raise ValueError('Incorrect reviewed RE-USE post-AEC scope')
    shared_map=bool(set(spec['files'])&SHARED_MAP)
    if shared_map and (set(spec['files'])!=SHARED_MAP or spec['workers'] or not spec.get('sharedMap')):raise ValueError('Incorrect shared map scope')
    guest_dimensions=bool(set(spec['files'])&GUEST_DIMENSIONS)
    if guest_dimensions and (set(spec['files'])!=GUEST_DIMENSIONS or spec['workers'] or not spec.get('guestDimensions')):raise ValueError('Incorrect guest dimensions scope')
    guest_presentation=bool(set(spec['files'])&GUEST_PRESENTATION)
    if guest_presentation and (set(spec['files'])!=GUEST_PRESENTATION or spec['workers'] or not spec.get('guestPresentation')):raise ValueError('Incorrect guest presentation scope')
    clock=catalog or GUEST_CLOCK in spec['files'] or shared_map or guest_dimensions or guest_presentation
    owner_pairing=not catalog and (bool(set(spec['files'])&(OWNER_GUEST_FEED|OWNER_HOME_HELPER|OWNER_CAPTURE|OWNER_SENSOR_SETTINGS)) or shared_map)
    if owner_pairing:
        if set(spec['files']) not in ((SHARED_MAP,) if shared_map else (OWNER_PAIRING,OWNER_GUEST_FEED,OWNER_GUEST_PERMISSIONS,OWNER_GUEST_ANNOUNCEMENTS,OWNER_HOME_MUSIC,OWNER_HOME_HELPER,OWNER_CAPTURE,OWNER_SENSOR_SETTINGS)) or spec['workers'] or not spec.get('ownerPairing'):raise ValueError('Incorrect owner publisher scope')
        incumbent_owner=owner_refresh('Inspect')
        prior_owner=read(folder/'active.json')['ownerPairing'] if rollback else spec['ownerPairing']
        if any(incumbent_owner[k]!=prior_owner[k] for k in ('pid','started','programHash','pairingHash','registryHash','media')):raise ValueError('Owner changed since receipt')
    if clock and not catalog and (len(spec['files'])!=(len(SHARED_MAP) if shared_map else len(GUEST_DIMENSIONS) if guest_dimensions else 1) or spec['workers'] or not spec.get('guest')):raise ValueError('Incorrect guest scope')
    if clock:
        incumbent=guest('Inspect',program_hash=entry_before)
        prior=read(folder/'active.json')['guest'] if rollback else spec['guest']
        if any(incumbent[k]!=prior[k] for k in ('pid','started','programHash')):raise ValueError('Guest reader changed since receipt')
        if incumbent['mediaChildren']:raise ValueError('Guest media is active. Wait for a quiet window before applying.')
    if shared_map and (len({v['after'] for v in spec['files'].values()})!=1 or len({v['source'] for v in spec['files'].values()})!=1):raise ValueError('Shared map copy disagreement')
    before=manifest.read_bytes()
    if not rollback and digest(before)!=spec['baseline']:raise ValueError('Assembly moved. Plan again against the current receipt.')
    updated=json.loads(before)
    changes=[]
    for k,rec in spec['files'].items():
        rel=rec['relative']
        if rel!=(('research/khronos-native-code/'+Path(k).name) if k.startswith(K) else k[2:]):raise ValueError('Unexpected destination')
        if not rollback:check(local(ROOT,rec['source']),rec['sourceSha'])
        src=folder/('prior' if rollback else 'next')/ROOTS[k[0]]/rel
        if not src.exists() and k.startswith('H/') and (folder/('prior' if rollback else 'next')/rel).is_file():src=folder/('prior' if rollback else 'next')/rel
        dest=destination(k,rel)
        old,new=(rec['after'],rec['before']) if rollback else (rec['before'],rec['after'])
        check(dest,old)
        if new is not None:check(src,new)
        data=src.read_bytes() if new else None
        if data is not None:syntax(data,k)
        changes.append((dest,old,data,dest.read_bytes() if old else None))
        if not k.startswith(K):
            if new is None:updated['files'].pop(k,None)
            else:updated['files'][k]=new
        entries=updated.setdefault('componentPaths',{})
        if rollback:
            if entries.get(k,{}).get('plan')!=args.id:raise ValueError('Restore the newer component version first')
            if rec['prior']:entries[k]=rec['prior']
            else:entries.pop(k,None)
        else:entries[k]=dict(relative=rel,sha=new,plan=args.id,sourceSha=rec['sourceSha'])
    for w in spec['workers']:
        if not w.isdecimal():raise ValueError('Invalid route')
        if not rollback:check(routes/f'{w}.json',digest((folder/'routes.before'/f'{w}.json').read_bytes()))
        worker('inspect',w)
    log=folder/(done+'-transaction')
    log.mkdir(exist_ok=False)
    atomic(log/'assembly.json',before)
    for w in spec['workers']:atomic(log/f'{w}.json',(routes/f'{w}.json').read_bytes())
    drained=[];restarted=[];applied=[]
    drained_guest=False
    next_guest=None;started_guest=None
    drained_owner=False;started_owner=None;next_owner=None
    try:
        if owner_pairing:
            atomic(log/'owner.before.json',encode(incumbent_owner))
            owner_refresh('Drain',log,incumbent_owner['pid']);drained_owner=True
        if clock:
            atomic(log/'guest.before.json',encode(incumbent))
            guest('Drain',log,incumbent['pid'],entry_before)
            drained_guest=True
        for w in spec['workers']:
            worker('drain',w);drained.append(w)
        check(manifest,digest(before))
        for dst,old,data,previous in changes:
            check(dst,old)
            if data is None:
                # Only a rollback may remove a file. It must be recorded as new
                # in this exact active plan and still match its postimage.
                if not rollback or old is None:raise ValueError('Not a release-owned new file')
                check(dst,old);dst.unlink()
            elif old is None:
                dst.parent.mkdir(parents=True,exist_ok=True)
                temporary=log/(uuid.uuid4().hex+'.new')
                temporary.write_bytes(data)
                os.link(temporary,dst)
                temporary.unlink()
            else:atomic(dst,data)
            applied.append((dst,previous,digest(data) if data is not None else None))
        atomic(manifest,encode(updated))
        for w in drained:
            worker('resume',w);restarted.append(w)
        for w in restarted:
            worker('status',w)
            atomic(log/f'{w}.after.json',(routes/f'{w}.json').read_bytes())
        for dst,_,body,_ in changes:check(dst,digest(body) if body is not None else None)
        if clock:
            ready=guest('Resume',log,incumbent['pid'],entry_after);started_guest=ready['active']
            next_guest=guest('Inspect',program_hash=entry_after)
            if next_guest['pid']!=ready['active']:raise ValueError('Guest readiness mismatch')
            atomic(log/'guest.after.json',encode(next_guest))
        if owner_pairing:
            ready=owner_refresh('Resume',log,incumbent_owner['pid']);started_owner=ready['active']
            next_owner=owner_refresh('Inspect')
            if next_owner['pid']!=started_owner:raise ValueError('Owner readiness mismatch')
            atomic(log/'owner.after.json',encode(next_owner))
        atomic(folder/(done+'.json'),encode(dict(time=time.time(),receipt=digest(manifest.read_bytes()),workers=restarted,guest=next_guest,ownerPairing=next_owner)))
    except BaseException:
        if started_owner:owner_refresh('Drain',log,started_owner)
        if started_guest:guest('Drain',log,started_guest,entry_after)
        for w in reversed(restarted):worker('drain',w)
        for dst,previous,postimage in reversed(applied):
            check(dst,postimage)
            if previous is None:dst.unlink()
            else:atomic(dst,previous)
        if applied:atomic(manifest,before)
        if drained_owner:
            restored_owner=owner_refresh('Resume',log)
            atomic(log/'owner.recovered.json',encode(restored_owner))
        if drained_guest:
            restored=guest('Resume',log,program_hash=entry_before)
            atomic(log/'guest.recovered.json',encode(restored))
        for w in drained:worker('resume',w)
        raise
    print(done,spec['id'],len(changes),'modules',len(restarted),'worker routes')
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('action',choices=['preview','plan','apply','rollback'])
parser.add_argument('modules',nargs='*')
parser.add_argument('--stage',required=True,type=Path)
parser.add_argument('--home',required=True,type=Path)
parser.add_argument('--platform',type=Path,help='Existing platform source when rendering templated CommonJS')
parser.add_argument('--owner',action='append',default=[],help='Affected worker name or its route receipt number')
parser.add_argument('--id')
parser.add_argument('--wait',type=float,default=5)
args=parser.parse_args()
stage=args.stage.resolve()
if stage.is_relative_to(ROOT) or stage.is_relative_to(args.home.resolve()):raise ValueError('Use a private assembled installation')
home=stage/'housebot';manifest=local(stage,'assembly.json')
layout=load()
routes=stage.parent/'routes'
private=stage.parent/'component-releases'
current=read(manifest)
route_khronos=False
if not current.get('existingPaths'):raise ValueError('Expected a bound existing installation')
if args.action in ('plan','preview'):plan()
else:
    # Take the same cross-process OS lock used by the other home workers.
    sys.path.insert(0,str(ROOT/'src/housebot/runtime'))
    from perception_scheduler import exclusive_resource
    with exclusive_resource(stage.parent/'component-release.lock') as held:
        if not held:raise RuntimeError('Another release is in progress')
        current=read(manifest)
        apply(args.action=='rollback')
