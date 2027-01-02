"""Make a reversible installation layout from the unified module source.

A staged directory is new and inert. This tool does not launch, provision, copy
runtime state, connect to a service or replace any existing directory.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
import posixpath
from pathlib import Path
import re
import subprocess
from installation_layout import apply
from installed_inputs import reconcile, installed_paths
from native_audio_assets import verify_native_audio

ROOT=Path(__file__).resolve().parents[1]
ROOTS={'H':'housebot','T':'turtle-hares'}

def mapped_imports(key,data,links,layout):
    if key not in links:return data
    source=ROOTS[key[0]]+'/'+key[2:]
    text=data.decode('utf8')
    for rel,role in links[key].items():
        if role not in layout:raise ValueError('Missing target '+role)
        target=ROOTS[role[0]]+'/'+role[2:]
        new=posixpath.relpath(target,posixpath.dirname(source))
        original=rel if rel.startswith('.') else './'+rel
        if not new.startswith('.'):new='./'+new
        # Staged component overlays used to assume a different parent directory.
        # Only rewrite exact quoted module paths, preserving their URL query suffix.
        text=re.sub(r"""(['"])"""+re.escape(original)+r"""(?=['"?#])""",lambda m:m[1]+new,text)
    return text.encode('utf8')

def load():
    sources=json.loads((ROOT/'modules/layout.json').read_bytes())
    revisions=ROOT/'modules/revisions.json'
    if revisions.exists():
        published=json.loads(revisions.read_bytes())
        for row in sources.values():
            if row['file'] in published:row['revision']=published[row['file']]
    revisions=ROOT/'modules/revisions.json'
    if revisions.exists():
        published=json.loads(revisions.read_bytes())
        for row in sources.values():
            if row['file'] in published:row['revision']=published[row['file']]
    revisions=ROOT/'modules/revisions.json'
    if revisions.exists():
        published=json.loads(revisions.read_bytes())
        for row in sources.values():
            if row['file'] in published:row['revision']=published[row['file']]
    workspaceAdditions={'T/control/receiver-transaction.mjs': 'modules/harness/control/receiver-transaction.mjs', 'T/control/conversation-principal.mjs': 'modules/harness/control/conversation-principal.mjs', 'T/control/owner-grant-reader.mjs': 'modules/harness/control/owner-grant-reader.mjs', 'T/control/owner-device-storage.mjs': 'modules/harness/control/owner-device-storage.mjs', 'T/control/owner-device-ingress.mjs': 'modules/harness/control/owner-device-ingress.mjs', 'T/control/paired-device-ingress.mjs': 'modules/harness/control/paired-device-ingress.mjs', 'H/research/housebot-app-stage/harness-owner-provider.mjs': 'modules/owner/housebot-app/harness-owner-provider.mjs', 'H/research/housebot-app-stage/incumbent-workspace.mjs': 'modules/owner/housebot-app/incumbent-workspace.mjs', 'H/research/housebot-app-stage/merge-workspace-history.mjs': 'modules/owner/housebot-app/merge-workspace-history.mjs', 'H/research/housebot-app-stage/owner-device-approval-provider.mjs': 'modules/owner/housebot-app/owner-device-approval-provider.mjs'}
    workspaceAdditions.update({'H/research/housebot-app-stage/light-controller-channel.mjs': 'modules/owner/housebot-app/light-controller-channel.mjs', 'H/research/housebot-app-stage/sensor-light-forwarder.mjs': 'modules/owner/housebot-app/sensor-light-forwarder.mjs', 'T/control/light-controller.mjs': 'modules/control/light-controller.mjs', 'T/control/light-operations.mjs': 'modules/control/light-operations.mjs', 'T/control/light-service.mjs': 'modules/control/light-service.mjs', 'T/control/receiver-light-operations.mjs': 'modules/control/receiver-light-operations.mjs', 'T/control/sensor-light-exchange.mjs': 'modules/control/sensor-light-exchange.mjs', 'T/control/tapo-client.mjs': 'modules/control/tapo-client.mjs', 'T/control/tapo-provider.py': 'modules/control/tapo-provider.py', 'T/control/tapo-worker.py': 'modules/control/tapo-worker.py'})
    additions=ROOT/'modules/additions.json'
    if additions.exists():
        for key,name in json.loads(additions.read_bytes()).items():
            if (key in sources or not ((key.startswith('H/') and key.endswith('.py')) or
                    (key.startswith('H/src/housebot/interfaces/splat-viewer/') and key.endswith(('.mjs','.html'))) or
                    (key.startswith('T/') and key.endswith('.cjs')) or (key=='H/research/spectate/guest-full-stage/registered-camera-snapshot.mjs' and name=='modules/guest/spectate/guest-full-stage/registered-camera-snapshot.mjs') or workspaceAdditions.get(key)==name or (key=='T/Housebot/intercom/reuse_streaming_enhancer.py' and name=='modules/intercom/reuse_streaming_enhancer.py') or (key=='T/HousebotConversation/owner-context.mjs' and name=='modules/intelligence/owner-context.mjs') or (key=='T/messages/site/drizzle/0022_owner_device_approval_targets.sql' and name=='modules/relay/migrations/0022_owner_device_approval_targets.sql') or (key=='H/research/housebot-app-stage/home-music-provider.mjs' and name=='modules/owner/housebot-app/home-music-provider.mjs') or (key=='H/research/housebot-app-stage/room-capture-partial.mjs' and name=='modules/owner/housebot-app/room-capture-partial.mjs')) or not name.startswith(('modules/','services/','src/','harness/'))):
                raise ValueError('Review new source mapping: '+key)
            path=safe(ROOT,name)
            if path.suffix!=Path(key).suffix:raise ValueError('Incompatible component type')
            sources[key]={'file':name,'sha':digest(path.read_bytes()),'added':True}
    links=json.loads((ROOT/'modules/links.json').read_bytes())
    for target,src in links.items():
        if target in sources or src not in sources:raise ValueError('Unresolved alias '+target)
        sources[target]={**sources[src],'alias':src,'observed':False}
    return sources

def safe(root,relative):
    if not relative or ':' in relative or '\\' in relative or '..' in Path(relative).parts:
        raise ValueError('Unexpected relative path')
    p=(root/relative).resolve()
    if not p.is_relative_to(root):raise ValueError('Path left its root')
    return p

def digest(data):return hashlib.sha256(data).hexdigest()

def inventory(layout):
    details=Counter()
    for src,row in layout.items():
        details[row['file'].split('/')[1] if row['file'].startswith('modules/') else 'shared']+=1
    return {'modules':dict(sorted(details.items())),'runtimePaths':len(layout),
            'uniqueSources':len({v['file'] for v in layout.values()}),
            'aliases':sum(1 for v in layout.values() if 'alias' in v),
            'observedEntrypoints':len([v for v in layout.values() if v.get('observed')]),
            'parameterized':len([v for v in layout.values() if v.get('bindings')])}

def parameter_index(layout):
    params={}
    for k,v in layout.items():
        for b in v.get('bindings',[]):
            if b['kind'].startswith('root-'):continue
            row=params.setdefault(b['key'],dict(kind=b['kind'],default=b['default'],usedBy=[]))
            if k not in row['usedBy']:row['usedBy'].append(k)
    return params

def render(template,bindings,base,values):
    if not bindings:return template
    text=template.decode('utf8')
    for b in bindings:
        name=b['key'];kind=b['kind']
        if kind=='module-path':
            # A source filename is stable across installations. Host labels are not.
            text=text.replace('__HB_'+name+'__-nemotron.mjs','remote-mac-nemotron.mjs')
        if kind.startswith('root-'):
            _,role,style=kind.split('-')
            path=base/ROOTS['H' if role=='home' else 'T']
            value=path.as_posix()
            if style!='slash' and os.name=='nt':
                value=str(path)
                if style in ('double','quad'):value=value.replace('\\','\\'*(4 if style=='quad' else 2))
        else:
            value=values.get(name,'remoteMac' if kind=='module-path' else b['default'])
        if not isinstance(value,str):raise ValueError('Binding must be text: '+name)
        text=text.replace('__HB_'+name+'__',value)
    if '__HB_' in text:raise ValueError('Unresolved source binding')
    return text.encode('utf8')

def build(layout,destination,values,installed=None):
    root=destination.resolve()
    if root.is_relative_to(ROOT):raise SystemExit('Choose an empty staging location outside this checkout')
    if root.exists():raise SystemExit('The target already exists. Choose a new stage directory.')
    parameters=parameter_index(layout)
    unknown=set(values)-set(parameters)
    if unknown:raise ValueError('Unknown binding names')
    root.mkdir(parents=True,mode=0o700)
    if installed and (values or any(root.is_relative_to(v) for v in installed.values())):
        raise ValueError('Use only external private output and the original operator configuration')
    hashes={}
    outputs={}
    overlays=json.loads((ROOT/'modules/overlay-imports.json').read_bytes())
    for key,row in layout.items():
        side,rel=key.split('/',1)
        target=safe(root,ROOTS[side]+'/'+rel)
        source=safe(ROOT,row['file'])
        data=source.read_bytes()
        if (row.get('revision') or not row.get('bindings')) and digest(data)!=row.get('revision',row['sha']):
            raise ValueError('Unexpected unmodified source drift: '+row['file'])
        mapped=row.get('alias',key)
        if installed and not row.get('added'):
            path,data=reconcile(installed,mapped,row,data)
            data=installed_paths(installed,mapped,path,apply(mapped,data))
        else:
            data=apply(mapped,render(data,row.get('bindings',[]),root,values))
        data=mapped_imports(key,data,overlays,layout)
        checksum=digest(data)
        platform_path=os.path.normcase(str(target))
        if platform_path in outputs:
            if outputs[platform_path]!=checksum:
                raise ValueError('Different modules share the same platform path: '+key)
        else:
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as fp:fp.write(data)
            outputs[platform_path]=checksum
        hashes[key]=checksum
    # The existing desktop config loader accepts installation roots here.
    platform=root/ROOTS['T']
    cfg={'windowsRepository':str(platform),'windowsRepositorySlash':platform.as_posix(),
         'windowsDevDirectory':str(root),'windowsDevDirectorySlash':root.as_posix()}
    with (platform/'config/local.json').open('x',encoding='utf8') as fp:json.dump(cfg,fp,indent=2)
    # Identity is a build input. Leave the original source snapshot and release IDs untouched.
    ui=subprocess.run(['node',str(ROOT/'tools/installed-ui.mjs'),str(root)],check=True,
                      capture_output=True,encoding='utf8')
    assets={}
    for name in json.loads(ui.stdout):
        if not name.startswith('turtle-hares/messages/site/'):raise ValueError('Unexpected client asset')
        assets[name]=digest(safe(root,name).read_bytes())
        legacy='T/'+name[len('turtle-hares/'):]
        if legacy in hashes:hashes[legacy]=assets[name]
    receipt={'layout':inventory(layout),'files':hashes,'assets':assets,'unbound':[] if installed else sorted(set(parameters)-set(values)),
             'privateBuild':bool(installed or values),'bindingCount':len(parameters),'existingPaths':bool(installed),
             'launched':False,'privateInputsImported':bool(values or installed)}
    (root/'assembly.json').write_text(json.dumps(receipt,indent=2),encoding='utf8')
    verify(layout,root)
    return receipt

def verify(layout,destination):
    root=destination.resolve()
    receipt=json.loads((root/'assembly.json').read_bytes())
    external=receipt.get('external',{})
    live=set(receipt['files'])|set(external)
    required={k for k,v in layout.items() if not v.get('added')}
    if set(receipt['files'])&set(external) or not required.issubset(live) or not live.issubset(layout):
        raise ValueError('Runtime file set changed')
    for key,expected in external.items():
        if not receipt.get('existingPaths') or not key.startswith(('H/research/vx-native/','H/research/octo-native/','H/research/khronos-native-provider/')):
            raise ValueError('Unexpected external source')
        target=root/ROOTS['H']/key[2:]
        if layout[key]['sha']!=expected or digest(target.read_bytes())!=expected:
            raise ValueError('Bound native provider drift: '+key)
    for key,update in receipt.get('componentPaths',{}).items():
        if key not in layout or not key.startswith(('H/','T/')):raise ValueError('Unknown component override')
        output=safe(root,ROOTS[key[0]]+'/'+update['relative'])
        if digest(output.read_bytes())!=update['sha']:raise ValueError('Component drift: '+key)
    for name,checksum in receipt.get('assets',{}).items():
        if digest(safe(root,name).read_bytes())!=checksum:raise ValueError('Client asset drift: '+name)
    for name,value in receipt['files'].items():
        side,rel=name.split('/',1)
        target=safe(root,ROOTS[side]+'/'+rel)
        if not target.is_file() or digest(target.read_bytes())!=value:
            raise ValueError('Stage drift: '+name)
    verify_native_audio(root,receipt)
    return receipt

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    actions=parser.add_subparsers(dest='action',required=True)
    actions.add_parser('inventory')
    actions.add_parser('bindings')
    make=actions.add_parser('build')
    make.add_argument('destination',type=Path)
    make.add_argument('--existing-home',type=Path,help='Private same-host assembly with an existing home source root')
    make.add_argument('--existing-platform',type=Path,help='Paired existing platform source root for the private assembly')
    make.add_argument('--values',type=Path,help='Private installation values outside the repository')
    actions.add_parser('verify').add_argument('destination',type=Path)
    a=parser.parse_args()
    layout=load()
    if a.action=='inventory':print(json.dumps(inventory(layout),indent=2));return
    if a.action=='bindings':print(json.dumps(parameter_index(layout),indent=2));return
    if a.action=='verify':
        r=verify(layout,a.destination)
    else:
        if a.values and a.values.resolve().is_relative_to(ROOT):raise ValueError('Keep operator settings outside the checkout.')
        if bool(a.existing_home)!=bool(a.existing_platform):raise ValueError('Supply both original roots')
        existing={'H':a.existing_home.resolve(),'T':a.existing_platform.resolve()} if a.existing_home else None
        r=build(layout,a.destination,json.loads(a.values.read_bytes()) if a.values else {},existing)
    print('Verified',len(r['files'])+len(r.get('external',{})),'installation paths. Private deployment values left unset:',len(r['unbound']))
    print('No processes launched. Review installation requirements before cutover.')

if __name__=='__main__':main()
