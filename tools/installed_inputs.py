"""Match the operator's approved source inputs for a private, same-host assembly."""
from pathlib import Path
import hashlib
import json

def original(roots,key,record):
    root=roots[key[0]]
    name=key[2:]
    pattern=name.replace('compile-pause-ingress/','compile-pause-*/').replace('remote-mac','*').replace('org.owner.','org.*.')
    candidates=[root/name] if pattern==name else root.glob(pattern)
    for p in candidates:
        if p.is_file() and not p.is_symlink():
            data=p.read_bytes()
            if hashlib.sha256(data).hexdigest()==record['sha']:
                return p,data
    raise ValueError('Installed source drift: '+key)

def reconcile(roots,key,row,template):
    path,raw=original(roots,key,row)
    revision=row.get('revision')
    if revision and hashlib.sha256(template).hexdigest()!=revision:raise ValueError('Changed canonical revision: '+key)
    revision=row.get('revision')
    if revision and hashlib.sha256(template).hexdigest()!=revision:raise ValueError('Changed canonical revision: '+key)
    revision=row.get('revision')
    if revision and hashlib.sha256(template).hexdigest()!=revision:raise ValueError('Changed canonical revision: '+key)
    # Use only previously indexed source spans, and only for an exact preimage.
    # Original installation roots still own mutable state and native dependencies.
    if row.get('bindings'):
        before=raw.decode('utf-8-sig')
        text=template.decode('utf8')
        for b in row['bindings']:
            i=b['start']
            text=text.replace('__HB_'+b['key']+'__',before[i:i+b['length']])
        template=text.encode('utf8')
    if not revision and template!=raw:raise ValueError('Reconstruction differs: '+key)
    if any(b['kind']=='module-path' for b in row.get('bindings',[])):
        # The host's label remains unchanged. Relative module paths follow the normalized source name.
        for b in row['bindings']:
            if b['kind']=='module-path':
                label=before[b['start']:b['start']+b['length']].encode()
                template=template.replace(label+b'-nemotron.mjs',b'remote-mac-nemotron.mjs')
    return path,template

RAW_BROKER='H/research/compile-pause-ingress/raw-snapshot-broker.py'

def broker_paths(data,original_home):
    # The canonical input may change sampling. Only relocate the existing
    # application root, keeping the encoder and its arguments byte-for-byte.
    old=('root=pathlib.Path("'+original_home.as_posix()+'")').encode()
    new=b'root=pathlib.Path(__file__).resolve().parents[2]'
    if data.count(new)==1 and old not in data:return data
    if data.count(old)!=1 or new in data:raise ValueError('Review raw broker root before staging')
    return data.replace(old,new,1)

OFFLOAD='H/research/native-camera-stage/automatic_offload_coordinator.py'

def offload_paths(data,original_home):
    """Resolve child programs at the new location. Keep original bundle and checkpoint paths."""
    source=data.decode('utf-8-sig').replace('\r\n','\n')
    existing=(original_home/'research/native-camera-stage').as_posix()
    declaration='ROOT=Path(__file__).parent;STATE='
    invoke='str(ROOT/name)'
    if source.count(declaration)!=1 or source.count(invoke)!=1:
        raise ValueError('Review native camera launcher paths before staging')
    source=source.replace(declaration,'INSTALL=Path(__file__).parent;ROOT=Path('+repr(existing)+');STATE=',1)
    source=source.replace(invoke,'str(INSTALL/name)',1)
    return source.encode('utf8')

def installed_paths(roots,key,path,data):
    if key==OFFLOAD:return offload_paths(data,roots['H'])
    if key==RAW_BROKER:return broker_paths(data,roots['H'])
    # The owner profile and its private provider environment are read by the
    # original, validating loader in place. No project key enters the build.
    if key=='T/messages/project-api-runtime.mjs':
        locator=b"const root=fileURLToPath(new URL('..',import.meta.url));"
        if data.count(locator)!=1:raise ValueError('Unexpected project runtime loader')
        return data.replace(locator,b'const root='+json.dumps(roots['T'].as_posix()).encode()+b';')
    if key=='T/config/machines.cjs':
        config=roots['T']/'config/local.json'
        if not config.is_file():raise ValueError('Missing existing machine profile')
        # Preserve references. No export of the profile or deployment credentials.
        return data.replace(b"path.join(__dirname,'local.json')",json.dumps(config.as_posix()).encode())
    return data
