"""Optional official RE-USE spectral streaming integration, separately installed model.
No capture, playback, network service, model weights or third-party implementation bundled.
"""
from __future__ import annotations
import os,sys,json,subprocess,threading,queue,time,tempfile,uuid
from pathlib import Path
import numpy as np
PIN='4c0c186272ca853cd18d832fc5c28777b62f32d1'
RATE=16000; HOP=320; WINDOW=640; CALL_FRAME=1280
STARTUP_TIMEOUT=300  # off-callback cold runtime/model/graph preparation
class CenteredPCMStream:
    """Periodic Hann, centered STFT, exact hop-wise weighted overlap-add.
    Delay on emitted PCM lattice = (1+ahead)*HOP; first valid hop is available
    after (2+ahead)*HOP input samples. The first reflection uses the second hop.
    """
    def __init__(self,model,ahead=0):
        if ahead not in (0,1,2):raise ValueError('official lookahead 0, 1 or 2')
        self.model=model;self.ahead=ahead;self.delay_samples=(1+ahead)*HOP;self.buffer_samples=(2+ahead)*HOP
        self.win=(.5-.5*np.cos(2*np.pi*np.arange(WINDOW)/WINDOW)).astype(np.float32);self.reset()
    def reset(self):
        self.model.reset();self.prev=None;self.pending=[];self.tail=None;self.first=True
    def _frame(self,x):
        spec=np.fft.rfft(x*self.win).astype(np.complex64)
        self.pending.append((np.log1p(np.abs(spec)).astype(np.float32),np.angle(spec).astype(np.float32)))
        if self.first and len(self.pending)<self.ahead+1:return None
        mag=np.stack([v[0] for v in self.pending],axis=-1);phase=np.stack([v[1] for v in self.pending],axis=-1);self.pending.clear()
        m,a=self.model(mag,phase);m=np.asarray(m,np.float32);a=np.asarray(a,np.float32)
        if m.shape!=(WINDOW//2+1,) or a.shape!=m.shape or not np.isfinite(m).all() or not np.isfinite(a).all():raise RuntimeError('RE-USE spectral output shape')
        with np.errstate(over='raise',invalid='raise'):linear=np.expm1(np.maximum(m,0))
        # Match the official streaming artifact guard after its first output.
        if not self.first and np.count_nonzero(linear==0)>len(linear)/2:linear.fill(0)
        self.first=False;frame=np.fft.irfft(linear*np.exp(1j*a),n=WINDOW).astype(np.float32)*self.win
        prior=self.tail;self.tail=frame[HOP:].copy()
        if prior is None:return None
        return (prior+frame[:HOP])/(self.win[HOP:]**2+self.win[:HOP]**2)
    def __call__(self,pcm):
        x=np.asarray(pcm,dtype=np.int16)
        if x.ndim!=1 or len(x)%HOP:raise ValueError('16k PCM16 in exact 20ms hops')
        output=[]
        for i in range(0,len(x),HOP):
            hop=x[i:i+HOP].astype(np.float32)/32768.;y=None
            if self.prev is not None:
                if self.tail is None and self.first and not self.pending:
                    # torch.stft center=True reflect: indexes HOP,...,1 precede sample 0.
                    left=np.concatenate((hop[:1],self.prev[:0:-1]));self._frame(np.concatenate((left,self.prev)))
                y=self._frame(np.concatenate((self.prev,hop)))
            self.prev=hop
            output.append(np.zeros(HOP,np.int16) if y is None else np.clip(np.rint(y*32768),-32768,32767).astype(np.int16))
        return np.concatenate(output) if output else np.empty(0,np.int16)
class OfficialModel:
    """Import the exact separately downloaded NVIDIA implementation; no substitutes."""
    def __init__(self,snapshot,layers,ahead):
        snapshot=Path(snapshot).resolve(strict=True)
        if snapshot.name!=PIN:raise RuntimeError('Use the documented pinned official HF snapshot')
        config=json.loads((snapshot/'config.json').read_bytes());stft=config['stft_cfg']
        if (stft['sampling_rate'],stft['n_fft'],stft['hop_size'],stft['win_size'],config['model_cfg']['compress_factor'])!=(8000,320,160,320,'relu_log1p'):raise RuntimeError('Official transform configuration changed')
        if not 3<=layers<=12 or ahead not in (0,1,2):raise ValueError('official latency configuration')
        os.environ['HF_HUB_OFFLINE']='1';sys.path.insert(0,str(snapshot))
        import torch
        from online_inference import StreamingSEMamba,SEMamba_decoder_list,config_path
        if Path(config_path).read_bytes()!=(snapshot/'config.json').read_bytes():raise RuntimeError('Official cached configuration does not match pinned snapshot')
        if not torch.cuda.is_available():raise RuntimeError('Official model requires CUDA')
        self.torch=torch;self.layers=layers;self.ahead=ahead;self.device=torch.device('cuda')
        model=SEMamba_decoder_list.from_pretrained(str(snapshot),cfg=config).to(self.device).eval();self.model=StreamingSEMamba(model).eval();self.offline_model=model
    def reset(self):self.model.reset((WINDOW//2+1)//2+1)
    def __call__(self,mag,phase):
        t=self.torch
        with t.inference_mode():
            x=t.from_numpy(mag).unsqueeze(0).to(self.device);y=t.from_numpy(phase).unsqueeze(0).to(self.device)
            m,p=self.model(x,y,self.layers,self.ahead)
            return m.detach().cpu().numpy()[0],p.detach().cpu().numpy()[0]

class StaticCudaGraphModel:
    """Replay the exact official zero-lookahead graph with persistent state.
    The official causal-convolution modules assign a new cache each call;
    CUDA replay cannot repeat Python assignments. Copy those next-state
    tensors back to their original stable addresses in the captured graph.
    Mamba's in-place states retain the same addresses. No weight or operator
    substitutions; the exact PCM equivalence/reset is tested separately.
    """
    def __init__(self,official):
        if official.ahead != 0:raise ValueError('static graph uses zero lookahead')
        self.official=official;self.core=official.model;self.torch=t=official.torch
        self.x=t.zeros((1,WINDOW//2+1,1),device=official.device);self.y=t.zeros_like(self.x)
        official.reset()
        side=t.cuda.Stream();side.wait_stream(t.cuda.current_stream())
        with t.cuda.stream(side),t.inference_mode():
            for _ in range(3):self.core(self.x,self.y,official.layers,0)
        t.cuda.current_stream().wait_stream(side)
        self.state=[(module,key,value) for module in self.core.modules()
                    for key,value in module._buffers.items()
                    if key in ('cache','conv_state','ssm_state') and value is not None]
        if not self.state:raise RuntimeError('Official graph has no streaming state')
        self.reset()
        self.graph=t.cuda.CUDAGraph()
        with t.inference_mode(),t.cuda.graph(self.graph):
            self.mag,self.phase=self.core(self.x,self.y,official.layers,0)
            for module,key,stable in self.state:
                updated=getattr(module,key)
                if updated is not stable:
                    if updated.shape!=stable.shape:raise RuntimeError('Official cache shape changed')
                    stable.copy_(updated);setattr(module,key,stable)
        self.reset()

    def reset(self):
        with self.torch.inference_mode():
            for module,key,stable in self.state:
                if getattr(module,key) is not stable:raise RuntimeError('Official graph state address changed')
                stable.zero_()

    def __call__(self,mag,phase):
        t=self.torch
        with t.inference_mode():
            self.x.copy_(t.from_numpy(mag).unsqueeze(0));self.y.copy_(t.from_numpy(phase).unsqueeze(0))
            self.graph.replay()
            return self.mag.detach().cpu().numpy()[0],self.phase.detach().cpu().numpy()[0]


def worker(snapshot,layers,ahead):
    # Stdout is a local fixed-frame PCM protocol, never logs. Imported library
    # logs use stderr. The owner independently installs/caches the model.
    stdin=sys.stdin.buffer;stdout=sys.stdout.buffer;sys.stdout=sys.stderr
    model=OfficialModel(snapshot,layers,ahead)
    model.torch.set_num_threads(1)  # measured streaming worker, no other runtime affected
    if ahead==0:model=StaticCudaGraphModel(model)
    stream=CenteredPCMStream(model,ahead)
    stream(np.zeros(CALL_FRAME*2,np.int16));stream.reset()
    stdout.write(b'R'+stream.delay_samples.to_bytes(2,'little')+stream.buffer_samples.to_bytes(2,'little'));stdout.flush()
    while True:
        cmd=stdin.read(1)
        if cmd in (b'',b'Q'):return
        if cmd==b'R':stream.reset();stdout.write(b'R');stdout.flush();continue
        if cmd!=b'P':raise RuntimeError('unknown PCM protocol command')
        raw=stdin.read(CALL_FRAME*2)
        if len(raw)!=CALL_FRAME*2:return
        out=stream(np.frombuffer(raw,dtype='<i2'));stdout.write(b'P'+out.astype('<i2',copy=False).tobytes());stdout.flush()
def configured_runtime_env(env=None):
    """Optional host-local installed dependency binding; environment wins.
    T/work is the established separately installed runtime/dependency area.
    Nothing in the portable source binds a particular machine or model cache.
    """
    result=dict(os.environ if env is None else env)
    if env is not None or result.get('HOUSEBOT_REUSE_PYTHON') or result.get('HOUSEBOT_REUSE_SNAPSHOT'):
        return result
    path=Path(__file__).resolve().parents[2]/'work'/'reuse-streaming.json'
    if not path.is_file():return result
    settings=json.loads(path.read_text(encoding='utf-8-sig'))
    if settings.get('schema')!=1:raise ValueError('RE-USE runtime binding schema')
    for key,target in (('python','HOUSEBOT_REUSE_PYTHON'),('snapshot','HOUSEBOT_REUSE_SNAPSHOT'),
                       ('wslDistro','HOUSEBOT_REUSE_WSL_DISTRO'),('workerScript','HOUSEBOT_REUSE_WORKER_SCRIPT')):
        value=settings.get(key)
        if value is not None:
            if not isinstance(value,str) or not value:raise ValueError('RE-USE runtime path')
            result[target]=value
    if not result.get('HOUSEBOT_REUSE_PYTHON') or not result.get('HOUSEBOT_REUSE_SNAPSHOT'):
        raise ValueError('Incomplete RE-USE runtime binding')
    result['HOUSEBOT_REUSE_EXIT_LAYER']=str(settings.get('exitLayer',3))
    result['HOUSEBOT_REUSE_LOOKAHEAD']=str(settings.get('lookahead',0))
    return result

class ReuseProvider:
    """One optional prewarmed external runtime; bounded single request and existing 80ms frame deadline."""
    def __init__(self,env=None):
        self.response=queue.Queue(maxsize=1);self.ready=False;self.failed=False;self.leased=False;self.resetting=False;self.proc=None;self.mutex=threading.Lock();self.status_path=None;self.generation=uuid.uuid4().hex
        try:self.env=configured_runtime_env(env)
        except (OSError,ValueError,TypeError,AttributeError):self.failed=True;return
        python=self.env.get('HOUSEBOT_REUSE_PYTHON');snapshot=self.env.get('HOUSEBOT_REUSE_SNAPSHOT')
        if python and snapshot:
            if env is None:
                work=Path(__file__).resolve().parents[2]/'work'
                if work.is_dir():self.status_path=work/'reuse-streaming-status.json'
            try:self.layers=int(self.env.get('HOUSEBOT_REUSE_EXIT_LAYER','3'));self.ahead=int(self.env.get('HOUSEBOT_REUSE_LOOKAHEAD','0'))
            except ValueError:self.failed=True;return
            distro=self.env.get('HOUSEBOT_REUSE_WSL_DISTRO');script=self.env.get('HOUSEBOT_REUSE_WORKER_SCRIPT',str(Path(__file__).resolve()))
            argv=(["wsl.exe","--distribution",distro,"--exec"] if distro and os.name=='nt' else [])+[python,script,'--worker',snapshot,str(self.layers),str(self.ahead)]
            self._status('warming')
            threading.Thread(target=self._start,args=(argv,),daemon=True,name='housebot-reuse-warm').start()
            timer=threading.Timer(STARTUP_TIMEOUT,self._startup_timeout);timer.daemon=True;timer.start()
    def _status(self,state):
        path=self.status_path
        if path is None:return
        try:
            if state in ('failed','closed') and path.is_file() and json.loads(path.read_text()).get('generation')!=self.generation:return
            body={'schema':1,'state':state,'generation':self.generation,'atMs':int(time.time()*1000),'ownerPid':os.getpid(),
                  'workerPid':self.proc.pid if self.proc is not None else None,
                  'exitLayer':getattr(self,'layers',None),'lookahead':getattr(self,'ahead',None)}
            if self.ready:body.update(delaySamples=self.delay_samples,bufferSamples=self.buffer_samples)
            fd,tmp=tempfile.mkstemp(prefix='.reuse-status-',dir=path.parent)
            try:
                with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(body,f)
                os.replace(tmp,path)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
        except (OSError,ValueError):pass
    def _startup_timeout(self):
        if not self.ready and not self.failed:self.abort()
    def _start(self,argv):
        try:
            env={**self.env,'HF_HUB_OFFLINE':'1'};p=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            with self.mutex:
                self.proc=p
                if self.failed:p.terminate();return
            hello=p.stdout.read(5)
            if len(hello)!=5 or hello[:1]!=b'R':raise RuntimeError('RE-USE startup failed')
            self.delay_samples=int.from_bytes(hello[1:3],'little');self.buffer_samples=int.from_bytes(hello[3:5],'little')
            if self.delay_samples!=(1+self.ahead)*HOP or self.buffer_samples!=(2+self.ahead)*HOP:raise RuntimeError('Unexpected RE-USE latency receipt')
            if self.failed:return
            self.ready=True;self._status('ready')
            while not self.failed:
                prefix=p.stdout.read(1)
                if prefix not in (b'R',b'P'):raise EOFError('RE-USE worker ended')
                data=p.stdout.read(CALL_FRAME*2) if prefix==b'P' else b''
                if prefix==b'P' and len(data)!=CALL_FRAME*2:raise EOFError('Incomplete PCM')
                self.response.put_nowait((prefix,data))
        except (OSError,ValueError,RuntimeError,EOFError,queue.Full):self.abort()
    def _request(self,cmd,body=b''):
        if not self.ready or self.failed or self.proc is None:raise RuntimeError('RE-USE not ready')
        try:
            self.proc.stdin.write(cmd+body);self.proc.stdin.flush();tag,data=self.response.get(timeout=CALL_FRAME/RATE)
            if tag!=cmd:raise RuntimeError('RE-USE response mismatch')
            return data
        except (OSError,ValueError,RuntimeError,queue.Empty):self.abort();raise RuntimeError('RE-USE missed existing PCM frame deadline')
    def acquire(self):
        if not self.ready or self.failed or self.leased or self.resetting:return False
        self.leased=True;return True
    def process(self,pcm):
        if not self.leased:raise RuntimeError('RE-USE not acquired')
        x=np.asarray(pcm,dtype='<i2');assert x.shape==(CALL_FRAME,)
        return np.frombuffer(self._request(b'P',x.tobytes()),dtype='<i2').copy()
    def release(self):
        if not self.leased:return
        self.resetting=True;self.leased=False
        def reset():
            try:self._request(b'R')
            except RuntimeError:pass
            finally:self.resetting=False
        threading.Thread(target=reset,daemon=True,name="housebot-reuse-reset").start()
    def abort(self,state="failed"):
        with self.mutex:
            if self.failed:return
            self.ready=False;self.failed=True;self.leased=False;p=self.proc
        def stop():
            self._status(state)
            if p is not None:
                try:
                    if p.poll() is None:p.terminate();p.wait(timeout=1)
                except (OSError,subprocess.TimeoutExpired):
                    try:p.kill()
                    except OSError:pass
        threading.Thread(target=stop,daemon=True,name='housebot-reuse-close').start()
    def close(self):self.abort("closed")
if __name__=='__main__':
    if len(sys.argv)!=5 or sys.argv[1]!='--worker':raise SystemExit('use --worker snapshot layers lookahead')
    worker(sys.argv[2],int(sys.argv[3]),int(sys.argv[4]))
