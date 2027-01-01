"""Prepare explicitly built native audio assets in a fresh, inert Windows assembly.

No downloads, service start, device access, live migration or implicit private inputs.
The caller supplies already-built upstream SpeexDSP and reviewed reference outputs.
"""
import argparse, importlib.util, json, os, struct, subprocess, sys, tempfile
from pathlib import Path
import assemble
from native_audio_assets import (SPEEX_KEY, SPEEX_REL, IDLE_KEY, IDLE_REL, IDLE_SOURCE,
                                 digest, path_at, expected_sha, reference_spec, verify_native_audio)

def load_speex_validator():
    spec = importlib.util.spec_from_file_location('speex_native', Path(__file__).with_name('native-speex-dependency.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.verify_library

def atomic(path, body):
    fd, name = tempfile.mkstemp(prefix='.native-audio-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def write_new(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:
        try:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            path.unlink()
            raise

def supplied(path, sha):
    if not path.is_file() or path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        raise ValueError('Explicit regular build artifact required')
    body = path.read_bytes()
    if digest(body) != expected_sha(sha):
        raise ValueError('Supplied native build digest changed')
    return body

def prepare(args, layout):
    stage = args.stage.resolve()
    if stage.is_relative_to(assemble.ROOT) or args.stage.is_symlink():
        raise ValueError('Choose an external inert assembly')
    manifest = path_at(stage, 'assembly.json')
    before = manifest.read_bytes()
    receipt = assemble.verify(layout, stage)
    if receipt.get('launched') is not False or receipt.get('existingPaths') or receipt.get('external') or receipt.get('componentPaths') or receipt.get('nativeDependencies'):
        raise ValueError('Use freshly built assembly; existing-runtime migration uses its own operator')
    spec = json.loads(supplied(args.reference_manifest, args.reference_manifest_sha))
    files = reference_spec(spec)
    if digest(path_at(stage, IDLE_SOURCE).read_bytes()) != spec['sourceSha']:
        raise ValueError('Reference build source does not match assembled source')
    payload = {SPEEX_REL: supplied(args.speex_dll, args.speex_sha)}
    payload.update({IDLE_REL + '/' + n: supplied(args.reference_build / n, h) for n, h in files.items()})
    targets = {rel:path_at(stage,rel) for rel in payload}
    if any(p.exists() for p in targets.values()) or path_at(stage, 'turtle-hares/work/WindowsPlaybackReference-idle-v1').exists():
        raise ValueError('Native output already exists; do not overwrite')
    # Same tested ABI and generated-only multichannel native check as existing installer.
    if load_speex_validator()(args.speex_dll.resolve(), args.speex_sha) != payload[SPEEX_REL]:
        raise ValueError('Speex artifact changed during check')
    exe = args.reference_build / 'WindowsPlaybackReference.exe'
    body = payload[IDLE_REL + '/' + exe.name]
    pe = struct.unpack_from('<I', body, 0x3c)[0]
    if body[:2] != b'MZ' or body[pe:pe+4] != b'PE\0\0' or struct.unpack_from('<H', body, pe+4)[0] != 0x8664:
        raise ValueError('Expected Windows x64 reference apphost')
    subprocess.run([str(exe.resolve()), 'selftest'], check=True, capture_output=True, timeout=8,
                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    for n, h in files.items():
        supplied(args.reference_build/n, h)
    result = {'check':True, 'generatedNativeChecks':True, 'assets':len(payload),
              'referenceSourceSha':spec['sourceSha'], 'existingPaths':False}
    if args.action == 'check':
        return result
    if manifest.read_bytes() != before:
        raise ValueError('Assembly changed during preparation')
    receipt['nativeDependencies'] = {
        SPEEX_KEY:{'relative':SPEEX_REL,'sha':args.speex_sha,'architecture':'x64'}, IDLE_KEY:spec}
    receipt['nativeAudioPrepared'] = True
    after = (json.dumps(receipt, indent=2, ensure_ascii=False)+'\n').encode()
    created = []
    try:
        for rel, body in payload.items():
            write_new(targets[rel], body)
            created.append(rel)
        verify_native_audio(stage, receipt)
        if manifest.read_bytes() != before:
            raise ValueError('Assembly receipt changed')
        atomic(manifest, after)
        assemble.verify(layout, stage)
    except BaseException:
        # No existing files are ever overwritten; remove only the exact new outputs.
        if manifest.read_bytes() == after:
            atomic(manifest, before)
        for rel in reversed(created):
            p = targets[rel]
            if p.is_file() and digest(p.read_bytes()) == digest(payload[rel]):
                p.unlink()
        # Remove only empty ordinary directories created for the versioned reference.
        version = path_at(stage, 'turtle-hares/work/WindowsPlaybackReference-idle-v1')
        for p in (version/'bin/Release/net9.0',version/'bin/Release',version/'bin',version):
            if p.is_dir() and not any(p.iterdir()):
                p.rmdir()
        raise
    return {**result, 'prepared':True, 'receiptSha':digest(after)}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('check','prepare'))
    for k in ('stage','speex-dll','reference-build','reference-manifest'):
        parser.add_argument('--'+k,type=Path,required=True)
    parser.add_argument('--speex-sha',required=True)
    parser.add_argument('--reference-manifest-sha',required=True)
    args=parser.parse_args()
    if os.name != 'nt':
        raise SystemExit('Native Windows audio preparation needs a Windows x64 host')
    sys.path.insert(0,str(assemble.ROOT/'src/housebot/runtime'))
    from perception_scheduler import exclusive_resource
    with exclusive_resource(args.stage.resolve().parent/'component-release.lock') as held:
        if not held:
            raise RuntimeError('Another component operation is in progress')
        print(json.dumps(prepare(args,assemble.load()),separators=(',',':')))

if __name__=='__main__':
    main()
