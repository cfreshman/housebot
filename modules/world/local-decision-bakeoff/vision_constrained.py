"""Request-scoped constrained VL fallback; no group restart or status impersonation.
Caller owns normal FIFO model request lease throughout. Original group/decision
identity must remain valid, and no group vision transition may be pending.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import socket,subprocess,threading,time,urllib.request
from serve_lfm3_vl import EXE,FFDIR,SPECS,PORT,fresh_capacity,health
HERE=Path(__file__).resolve().parent
ACTIVE=ContextVar('housebot_constrained_vision',default=None)

def identity():return ACTIVE.get()

def command():
    spec=SPECS['vl']
    assert EXE.is_file() and spec['model'].stat().st_size==spec['size'] and spec['proj'].stat().st_size==spec['projSize']
    return [str(EXE),'-m',str(spec['model']),'--mmproj',str(spec['proj']),'--alias',spec['alias'],'-c','4096','-b','128','-ub','128','--load-mode','mmap','--parallel','1','-t','2','-tb','2','--host','127.0.0.1','--port',str(PORT),'--no-webui','--no-warmup','--video-fps','2.0','--video-timestamp-interval','500','--video-ffmpeg-dir',str(FFDIR),'--temp','0.1','--top-p','1.0','--top-k','50','--min-p','0.0','--repeat-penalty','1.1','--timeout','90','-ngl','auto','--fit','on','--fit-target','1280','-fitc','4096','--device','Vulkan0','--no-mmproj-offload']

def eligible(kind,variant,g,v,decision_ready,switch_pending):
    if kind!='vision' or variant!='vl' or switch_pending or not decision_ready:return False
    if g.get('state')!='vision-unavailable' or v.get('state')!='unavailable' or g.get('supervisorPid')!=v.get('supervisorPid'):return False
    # The regular full variant remains preferred whenever its original admission is met.
    return isinstance(g.get('gpuFreeMiB'),(int,float)) and 2048<=g['gpuFreeMiB']<2950

@contextmanager
def admitted(valid):
    stopped=lambda:not valid()
    if stopped() or not fresh_capacity(time.time(),2048,2048,stopped):raise RuntimeError('constrained VL headroom unavailable')
    # Fail if another actual listener owns the established endpoint.
    with socket.socket() as s:s.bind(('127.0.0.1',PORT))
    done=threading.Event();fault=[];monitor=None;token=None
    def check():
        if not valid():raise RuntimeError('constrained VL owner changed')
        h=health()
        if h['gpu']['freeMiB']<1024:raise RuntimeError('constrained VL reserve violated')
    def stop_child(p):
        if p.poll() is None:p.terminate()
    with (HERE/'vision-constrained-service.log').open('ab') as log:
        p=subprocess.Popen(command(),stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        try:
            end=time.monotonic()+55
            while time.monotonic()<end:
                if p.poll() is not None:raise RuntimeError('constrained VL exited')
                check()
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/health',timeout=1) as r:
                        if r.status==200:break
                except OSError:pass
                time.sleep(.5)
            else:raise RuntimeError('constrained VL startup timeout')
            if not fresh_capacity(time.time(),0,1024,stopped,seconds=12):raise RuntimeError('constrained VL post-load reserve unavailable')
            def watch():
                while not done.wait(.5):
                    try:check()
                    except (OSError,ValueError,KeyError,RuntimeError) as exc:
                        fault.append(type(exc).__name__);stop_child(p);return
            monitor=threading.Thread(target=watch,daemon=True);monitor.start()
            token=ACTIVE.set((SPECS['vl']['alias'],SPECS['vl']['label'],False))
            yield
            if fault:raise RuntimeError('constrained VL interrupted; no completed result')
        finally:
            if token is not None:ACTIVE.reset(token)
            done.set()
            if monitor is not None:monitor.join(timeout=2)
            stop_child(p)
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
