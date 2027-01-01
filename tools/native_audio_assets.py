"""Known optional Windows native audio assets in a standard assembly receipt."""
from pathlib import Path
import hashlib, re

SPEEX_KEY = 'speexdsp-echo-windows-x64'
SPEEX_REL = 'turtle-hares/work/aec-speexdsp-build/build/Release/libspeexdsp.dll'
IDLE_KEY = 'windows-playback-reference-idle-v1'
IDLE_REL = 'turtle-hares/work/WindowsPlaybackReference-idle-v1/bin/Release/net9.0'
IDLE_SOURCE = 'turtle-hares/work/WindowsPlaybackReference-parent-lease-candidate/Program.cs'
IDLE_FILES = frozenset(('WindowsPlaybackReference.exe', 'WindowsPlaybackReference.dll',
                        'WindowsPlaybackReference.deps.json', 'WindowsPlaybackReference.runtimeconfig.json'))

def digest(data):
    return hashlib.sha256(data).hexdigest()

def path_at(root, relative):
    root = root.resolve()
    p = root / relative
    if not p.resolve().is_relative_to(root) or any(
            q.is_symlink() or getattr(q, 'is_junction', lambda: False)()
            for q in (p, *p.parents) if q != root and q.is_relative_to(root)):
        raise ValueError('Native artifact path must be ordinary and inside the assembly')
    return p

def expected_sha(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-f0-9]{64}', value):
        raise ValueError('Expected lowercase SHA-256')
    return value

def reference_spec(spec):
    if set(spec) != {'relative', 'sourceSha', 'files'} or spec['relative'] != IDLE_REL:
        raise ValueError('Unexpected native reference bundle')
    expected_sha(spec['sourceSha'])
    if set(spec['files']) != IDLE_FILES:
        raise ValueError('Native reference bundle file set changed')
    return {name: expected_sha(h) for name, h in spec['files'].items()}

def verify_native_audio(root, receipt):
    deps = receipt.get('nativeDependencies', {})
    if receipt.get('nativeAudioPrepared') and not {SPEEX_KEY, IDLE_KEY}.issubset(deps):
        raise ValueError('Prepared native audio asset set is incomplete')
    def check(relative, expected):
        p = path_at(root, relative)
        if not p.is_file() or digest(p.read_bytes()) != expected_sha(expected):
            raise ValueError('Native audio asset drift: ' + relative)
    if SPEEX_KEY in deps:
        spec = deps[SPEEX_KEY]
        if spec.get('relative') != SPEEX_REL or spec.get('architecture') != 'x64':
            raise ValueError('Unexpected SpeexDSP asset')
        check(SPEEX_REL, spec['sha'])
    if IDLE_KEY in deps:
        spec = deps[IDLE_KEY]
        for name, h in reference_spec(spec).items():
            check(IDLE_REL + '/' + name, h)
        if receipt.get('nativeAudioPrepared'):
            check(IDLE_SOURCE, spec['sourceSha'])
