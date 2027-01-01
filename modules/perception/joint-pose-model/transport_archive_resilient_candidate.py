"""Nonblocking exact compressed camera datagram archive with original receive clock."""
import hashlib,json,os,pathlib,queue,re,struct,threading,time
WEEK=604800
ENTRY=struct.Struct("<QQQI") # receiver UTC ns, monotonic ns, stream byte offset, length
ARCHIVE_NAME=re.compile(r"camera-(\d{10})-([0-9a-f]{32})\.(ts|idx|json)$")
def root_for(state):
    try:
        cfg=json.loads((pathlib.Path(state)/"historical-sensor-policy.json").read_text(encoding="utf-8-sig"))
        if cfg.get("enabled") is not True or cfg.get("retentionSeconds")!=WEEK:return None
        return pathlib.Path(cfg["root"]).resolve()/"transport"
    except (OSError,ValueError,KeyError):return None

class AtomicMetadata:
    """Coalesce latest metadata per exact target, retry independently of packet writes."""
    def __init__(self):
        self.pending={};self.failures=0;self.last_error=None
    def put(self,target,doc):
        target=pathlib.Path(target)
        self.pending[target]=(doc,self.pending.get(target,(None,0.0))[1])
    def drain(self,limit=4):
        now=time.monotonic()
        for target,(doc,due) in list(self.pending.items()):
            if limit<=0:break
            if due>now:continue
            limit-=1
            tmp=target.with_suffix('.tmp')
            try:
                tmp.write_text(json.dumps(doc,separators=(',',':')),encoding='utf-8')
                os.replace(tmp,target)
                del self.pending[target]
            except OSError as e:
                self.failures+=1;self.last_error=type(e).__name__
                self.pending[target]=(doc,now+.10)

class TransportArchive:
    def __init__(self,state,source,mode="inline",supervisor_restarts=0,supervisor_lost=0):
        self.state=pathlib.Path(state);self.source=source
        if not re.fullmatch("[A-Za-z0-9_-]{1,80}",source):raise ValueError("source")
        self.root=root_for(self.state);self.mode=mode
        try:
            cfg=json.loads((self.state/"historical-sensor-policy.json").read_text(encoding="utf-8-sig"))
            if cfg.get("transportModes",{}).get(source,"inline")!=mode:self.root=None
        except (OSError,ValueError,TypeError):self.root=None
        self.meta=AtomicMetadata();self.supervisor_restarts=supervisor_restarts;self.supervisor_lost=supervisor_lost;self.q=queue.Queue(maxsize=4096);self.closed=threading.Event();self.dropped=0;self.written=0;self.bytes=0;self.error=None;self.last=None
        self.thread=threading.Thread(target=self.run,daemon=True,name="archive-"+source);self.thread.start()
    def offer(self,data,mono,utc,epoch):
        if self.closed.is_set() or self.root is None:return
        try:self.q.put_nowait((bytes(data),int(mono),int(utc),str(epoch)))
        except queue.Full:self.dropped+=1
    def close(self):
        self.closed.set();self.thread.join(timeout=4)
    def run(self):
        if self.root is None:return
        root=(self.root/self.source).resolve()
        root.mkdir(parents=True,exist_ok=True)
        if root.parent!=self.root.resolve():return
        segment=None;stream=idx=None;count=offset=0;first=last=None;drop_start=0;last_flush=last_prune=0.
        def finish():
            nonlocal stream,idx
            if stream:stream.flush();stream.close();stream=None
            if idx:idx.flush();idx.close();idx=None
        def heartbeat(complete=False):
            if stream:stream.flush();idx.flush()
            if segment is not None:
                doc={"schema":1,"source":self.source,"transportEpoch":segment[1],"minute":segment[0],"firstReceivedUtcNs":first,"lastReceivedUtcNs":last,"datagrams":count,"bytes":offset,"collectorQueueDrops":self.dropped-drop_start,"complete":complete,"timeBasis":("local fanout subscriber UTC and monotonic; MPEG-TS native timestamps preserved, not optical exposure" if self.mode=="subscriber" else "original camera packet receiver UTC and monotonic; MPEG-TS native timestamps preserved, not optical exposure"),"archiveCaptureMode":self.mode}
                target=root/(("camera-%010d-%s.json")%segment);self.meta.put(target,doc);self.meta.drain()
            target=self.state/("transport-archive-"+self.source+".json")
            self.meta.put(target,{"schema":1,"source":self.source,"at":time.time(),"enabled":True,"archiveCaptureMode":self.mode,"receivedDatagrams":self.written,"receivedBytes":self.bytes,"queueDrops":self.dropped,"lastReceivedUtcNs":self.last,"error":self.error,"retentionSeconds":WEEK,"metadataWriteFailures":self.meta.failures,"metadataLastError":self.meta.last_error,"metadataPending":len(self.meta.pending),"supervisorRestarts":self.supervisor_restarts,"supervisorLostOrUncommittedDatagrams":self.supervisor_lost});self.meta.drain()
        try:
            while not self.closed.is_set() or not self.q.empty():
                now=time.time()
                try:data,mono,utc,epoch=self.q.get(timeout=.25)
                except queue.Empty:
                    if now-last_flush>1:heartbeat();last_flush=now
                    continue
                if not re.fullmatch("[0-9a-f]{32}",epoch):self.dropped+=1;continue
                key=(utc//60000000000,epoch)
                if key!=segment:
                    if segment is not None:heartbeat(True);finish()
                    segment=key;prefix=("camera-%010d-%s")%segment
                    # Every epoch is unique to the original transport. Existing
                    # files are never overwritten; preserve exact append offsets.
                    stream=(root/(prefix+".ts")).open("ab",buffering=65536)
                    idx=(root/(prefix+".idx")).open("ab",buffering=65536)
                    offset=stream.tell();count=idx.tell()//ENTRY.size;first=utc;last=utc;drop_start=self.dropped
                stream.write(data);idx.write(ENTRY.pack(utc,mono,offset,len(data)))
                count+=1;offset+=len(data);last=utc;self.last=utc;self.written+=1;self.bytes+=len(data)
                if now-last_flush>1:heartbeat();last_flush=now
                if now-last_prune>600:
                    cutoff=int((now-WEEK)//60)
                    for path in root.iterdir():
                        m=ARCHIVE_NAME.fullmatch(path.name)
                        if m and int(m[1])<cutoff and (segment is None or int(m[1])!=segment[0]) and path.resolve().parent==root:
                            try:path.unlink()
                            except OSError:pass
                    last_prune=now
            heartbeat(True)
        except (OSError,ValueError,struct.error) as e:self.error=type(e).__name__
        finally:
            finish()
            if self.error:
                try:heartbeat(False)
                except OSError:pass

