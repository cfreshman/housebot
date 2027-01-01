"""Owner broker adapter for one fixed authenticated Rain SSH subprocess."""
import json,queue,struct,subprocess,threading,time

class RainSession:
    def __init__(self, argv, *, spawn=subprocess.Popen):
        self.argv=tuple(argv);self.spawn=spawn
        self.lock=threading.RLock();self.proc=None;self.receipts=None
        self.job=None;self.closed=False
    def _receive(self, proc, receipts):
        try:
            while True:
                line=proc.stdout.readline(4097)
                if not line: break
                if len(line)>4096: raise ValueError("oversize receipt")
                value=json.loads(line)
                if not isinstance(value,dict): raise ValueError("bad receipt")
                receipts.put((time.monotonic(),value),timeout=1)
        except (OSError,ValueError,queue.Full): pass
        finally:
            try: receipts.put_nowait((time.monotonic(),{"state":"transport-closed"}))
            except queue.Full: pass
    def _retire_locked(self):
        proc=self.proc
        self.proc=None;self.receipts=None;self.job=None
        if proc:
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill();proc.wait(timeout=2)
            for pipe in (proc.stdin,proc.stdout):
                try:pipe.close()
                except OSError:pass
    def _get(self, proc, receipts, timeout):
        t,value=receipts.get(timeout=timeout)
        if value.get("state") in ("transport-closed","interrupted"):
            raise RuntimeError("Rain session interrupted")
        return t,value
    def _warm_locked(self):
        if self.proc is None or self.proc.poll() is not None:
            self._retire_locked()
            self.proc=self.spawn(self.argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            self.receipts=queue.Queue(maxsize=8)
            threading.Thread(target=self._receive,args=(self.proc,self.receipts),daemon=True).start()
            _,hello=self._get(self.proc,self.receipts,8)
            if hello!={"state":"session-ready","version":1}:raise ValueError("Rain session handshake")
    def warm(self):
        with self.lock:
            if self.closed or self.job is not None:return
            try:self._warm_locked()
            except BaseException:self._retire_locked();raise
    def begin(self, verify=False):
        with self.lock:
            if self.closed or self.job is not None: raise RuntimeError("Rain unavailable or busy")
            try:
                self._warm_locked()
                job=RainJob(self,self.proc,self.receipts,verify)
                self.job=job
                job.proc.stdin.write(b"V" if verify else b"P");job.proc.stdin.flush()
                return job
            except BaseException:
                self._retire_locked();raise
    def close(self):
        with self.lock:self.closed=True;self._retire_locked()
    def abort(self, job):
        with self.lock:
            if self.job is job:self._retire_locked()
    def finish(self, job):
        with self.lock:
            if self.job is not job:raise RuntimeError("stale Rain job")
            self.job=None

class RainJob:
    def __init__(self,parent,proc,receipts,verify):
        self.parent=parent;self.proc=proc;self.receipts=receipts
        self.verify=verify;self.ended=False;self.finished=False
    def receipt(self,timeout):
        return self.parent._get(self.proc,self.receipts,timeout)
    def write(self,pcm):
        if self.ended or not pcm or len(pcm)>16384 or len(pcm)%2:raise ValueError("bad PCM frame")
        self.proc.stdin.write(struct.pack("!I",len(pcm))+pcm);self.proc.stdin.flush()
    def end(self):
        if self.ended:raise RuntimeError("job ended")
        self.ended=True;self.proc.stdin.write(b"\0"*4);self.proc.stdin.flush()
    def confirm(self):
        if not self.ended:raise RuntimeError("missing PCM END")
        _,result=self.receipt(5)
        if result!={"state":"job-complete","version":1}:raise RuntimeError("unconfirmed Rain reset")
        self.parent.finish(self);self.finished=True
    def abort(self):
        if not self.finished:self.parent.abort(self)
