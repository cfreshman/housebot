"""Install the explicitly supplied SpeexDSP native dependency into an existing private assembly.
No fetching, broad tree copy, service restart or change to source/permissions.
"""
from pathlib import Path
import argparse,hashlib,json,os,struct,ctypes,tempfile,sys
REL='turtle-hares/work/aec-speexdsp-build/build/Release/libspeexdsp.dll'
KEY='speexdsp-echo-windows-x64'
def sha(b):return hashlib.sha256(b).hexdigest()
def atomic(path,data):
    fd,tmp=tempfile.mkstemp(prefix='.speex-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def verify_library(path,expected):
    if not path.is_file() or path.is_symlink():raise ValueError('Use an explicitly supplied regular native library')
    b=path.read_bytes()
    if sha(b)!=expected:raise ValueError('Native dependency digest changed')
    if b[:2]!=b'MZ' or len(b)<64:raise ValueError('Expected Windows native library')
    pe=struct.unpack_from('<I',b,0x3c)[0]
    if b[pe:pe+4]!=b'PE\0\0' or struct.unpack_from('<H',b,pe+4)[0]!=0x8664 or ctypes.sizeof(ctypes.c_void_p)!=8:raise ValueError('Expected x64 process and native library')
    lib=ctypes.CDLL(str(path))
    for name in ('speex_echo_state_init','speex_echo_state_init_mc','speex_echo_ctl','speex_echo_state_reset','speex_echo_state_destroy','speex_echo_cancellation','speex_resampler_init_frac','speex_resampler_set_rate_frac','speex_resampler_process_int','speex_resampler_skip_zeros','speex_resampler_destroy'):getattr(lib,name)
    lib.speex_echo_state_init_mc.argtypes=[ctypes.c_int]*4;lib.speex_echo_state_init_mc.restype=ctypes.c_void_p
    lib.speex_echo_ctl.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_void_p];lib.speex_echo_ctl.restype=ctypes.c_int
    lib.speex_echo_state_destroy.argtypes=[ctypes.c_void_p]
    p=ctypes.POINTER(ctypes.c_int16);lib.speex_echo_cancellation.argtypes=[ctypes.c_void_p,p,p,p]
    state=lib.speex_echo_state_init_mc(160,5600,1,2)
    if not state:raise ValueError('Native echo allocation failed')
    try:
        rate=ctypes.c_int(16000)
        if lib.speex_echo_ctl(state,24,ctypes.byref(rate))!=0:raise ValueError('Native echo sample rate rejected')
        a=(ctypes.c_int16*160)();b2=(ctypes.c_int16*320)();out=(ctypes.c_int16*160)();lib.speex_echo_cancellation(state,a,b2,out)
        if any(out):raise ValueError('Native generated-silence control failed')
    finally:lib.speex_echo_state_destroy(state)
    return b
def operate(mode,stage,source,expected,receipt_dir):
    stage=stage.resolve();dest=stage/REL;manifest=stage/'assembly.json'
    if not manifest.is_file() or not json.loads(manifest.read_bytes()).get('existingPaths'):raise ValueError('Expected existing private assembly')
    if any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in [dest,*dest.parents] if p!=stage and p.is_relative_to(stage)):raise ValueError('Native target must be an ordinary private installation path')
    if not dest.resolve().is_relative_to(stage):raise ValueError('Native target outside private assembly')
    previous=manifest.read_bytes();doc=json.loads(previous)
    if mode=='rollback':
        rec=json.loads((receipt_dir/'active.json').read_bytes())
        if rec['after']!=expected or rec['stage']!=str(stage) or not dest.is_file() or sha(dest.read_bytes())!=expected or sha(previous)!=rec['manifestAfter']:raise ValueError('Changed since native dependency activation')
        prior=(receipt_dir/'assembly.before.json').read_bytes()
        if sha(prior)!=rec['manifestBefore']:raise ValueError('Rollback receipt mismatch')
        dest.unlink();atomic(manifest,prior)
        (receipt_dir/'restored.json').write_text(json.dumps({'sha':expected,'restored':True}),encoding='utf8')
        return {'restored':True,'sha':expected}
    if dest.exists() or KEY in doc.get('nativeDependencies',{}):raise ValueError('Native dependency target already exists; do not overwrite')
    body=verify_library(source.resolve(),expected)
    result={'sourceSha':expected,'targetMissing':True,'manifestBefore':sha(previous),'relative':REL,'architecture':'x64','exportsVerified':True}
    if mode=='check':return result
    if receipt_dir.exists():raise ValueError('Choose a new private receipt directory')
    receipt_dir.mkdir(parents=True);(receipt_dir/'assembly.before.json').write_bytes(previous)
    doc.setdefault('nativeDependencies',{})[KEY]={'relative':REL,'sha':expected,'architecture':'x64'}
    after=(json.dumps(doc,indent=2,ensure_ascii=False)+'\n').encode()
    dest.parent.mkdir(parents=True,exist_ok=True)
    if manifest.read_bytes()!=previous or dest.exists():raise ValueError('Assembly changed during dependency check')
    try:
        fd,tmp=tempfile.mkstemp(prefix='.speex-native-',dir=dest.parent)
        try:
            with os.fdopen(fd,'wb') as f:f.write(body);f.flush();os.fsync(f.fileno())
            if os.name!='nt' or dest.exists():raise ValueError('Expected absent Windows native dependency')
            os.rename(tmp,dest)  # same-volume atomic, never replace an existing Windows file
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        if sha(dest.read_bytes())!=expected:raise ValueError('Native dependency readback mismatch')
        atomic(manifest,after)
        (receipt_dir/'active.json').write_text(json.dumps({'stage':str(stage),'after':expected,'manifestBefore':sha(previous),'manifestAfter':sha(after),'relative':REL}),encoding='utf8')
    except BaseException:
        if dest.exists() and sha(dest.read_bytes())==expected:dest.unlink()
        if manifest.read_bytes()==after:atomic(manifest,previous)
        raise
    return {**result,'active':True,'manifestAfter':sha(after)}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('check','install','rollback'));p.add_argument('--stage',type=Path,required=True);p.add_argument('--source',type=Path,required=True);p.add_argument('--sha',required=True);p.add_argument('--receipt',type=Path,required=True);p.add_argument('--scheduler-source',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.scheduler_source.resolve()));from perception_scheduler import exclusive_resource
    with exclusive_resource(a.stage.resolve().parent/'component-release.lock') as held:
        if not held:raise RuntimeError('Another release is in progress')
        print(json.dumps(operate(a.mode,a.stage,a.source,a.sha,a.receipt),separators=(',',':')))