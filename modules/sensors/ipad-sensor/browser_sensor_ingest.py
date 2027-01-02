"""PC-local browser sensor ingress. Called only by authenticated E2E sensor provider."""
import base64,hashlib,json,math,os,re,sqlite3,sys,time,io,threading
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime,timezone
def worker_startup(stage):
    if __name__=="__main__":
        print(json.dumps({"type":"worker-startup","stage":stage,"elapsedMs":round((time.monotonic()-_worker_start)*1000)},separators=(",",":")),flush=True)
_worker_start=time.monotonic()
worker_startup("imports")
from PIL import Image
import numpy as np
import audioop
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'question-loop-stage'))
import sensor_archive as archive
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'question-loop-stage'/'remote-microphones'))
import ingress_spool
from browser_archive_outbox import ArchiveOutbox
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"src"))
from housebot.runtime.observation import pcm_observation,channel_observation,source_clock_observation
worker_startup("imports-complete")
UUID=re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
KEY=re.compile(r'^[a-z][a-z0-9-]{0,31}$')
def utc(t):return datetime.fromtimestamp(t,timezone.utc).isoformat()
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def validnum(x,lo,hi):return type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi
def integer(x,lo,hi):return type(x) is int and lo<=x<=hi
def atomic(p,x):
    tmp=p.with_name(p.name+'.'+str(os.getpid())+'.tmp');tmp.write_text(json.dumps(x,sort_keys=True,separators=(',',':')),encoding='utf8');os.replace(tmp,p)
@contextmanager
def cold_io_background():
    """Use OS background I/O scheduling solely for closed-partition work."""
    state={'supported':os.name=='nt','entered':False,'restored':None,'entryCode':None,'exitCode':None}
    token=None
    if state['supported']:
        try:
            import ctypes
            from ctypes import wintypes
            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            current=kernel.GetCurrentThread
            current.argtypes=[];current.restype=wintypes.HANDLE
            priority=kernel.SetThreadPriority
            priority.argtypes=[wintypes.HANDLE,ctypes.c_int];priority.restype=wintypes.BOOL
            handle=current()
            # THREAD_MODE_BACKGROUND_BEGIN: current thread only. This lowers
            # resource scheduling priorities for CPU, disk and memory.
            if priority(handle,0x00010000):
                state['entered']=True;token=(priority,handle)
            else:state['entryCode']=ctypes.get_last_error()
        except (OSError,AttributeError):
            state['entryCode']='unavailable'
    try:yield state
    finally:
        if token is not None:
            priority,handle=token
            state['restored']=bool(priority(handle,0x00020000))
            if not state['restored']:state['exitCode']=ctypes.get_last_error()

class Ingest:
    def __init__(self,state):
        worker_startup("archive-policy")
        self.state=Path(state);self.cold=archive.policy(self.state);self.hot=archive.spool_policy(self.state)
        if self.cold is None or self.hot is None:raise ValueError('Seven-day durable storage policy unavailable')
        worker_startup("receipt-db")
        self.hot[0].mkdir(parents=True,exist_ok=True);self.d=sqlite3.connect(self.hot[0]/'browser-sensor-receipts.sqlite',check_same_thread=False,timeout=10)
        self.d.executescript("""PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS source(id TEXT PRIMARY KEY,ownerHash TEXT NOT NULL,key TEXT NOT NULL,kind TEXT NOT NULL,doc TEXT NOT NULL,last REAL);
        CREATE TABLE IF NOT EXISTS packet(id TEXT PRIMARY KEY,source TEXT NOT NULL,sha TEXT NOT NULL,t REAL NOT NULL,observed_ns INTEGER NOT NULL,accepted INTEGER NOT NULL DEFAULT 0);
        CREATE INDEX IF NOT EXISTS packet_time ON packet(source,t);
        CREATE TABLE IF NOT EXISTS audio_checkpoint(source TEXT PRIMARY KEY,doc TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS diagnostic(id INTEGER PRIMARY KEY,ownerHash TEXT NOT NULL,source TEXT,kind TEXT NOT NULL,received REAL NOT NULL,doc TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS diagnostic_time ON diagnostic(received);""")
        self.lock=threading.RLock();self.registry_lock=threading.RLock();self.last_prune=0;self.last_registry=0;self.capacity_snapshot=None;self.capacity_at=0
        worker_startup("archive-outbox")
        self.timing_lock=threading.Lock();self.timing_active=None;self.timing_recent=[];self.maintenance_state={"stage":"not-started"}
        self.outbox=ArchiveOutbox(self,archive)
        worker_startup("video-bridge")
        self.projection_lock=threading.Lock();self.projection_stop=threading.Event();self.projection_wake=threading.Event()
        self.latest_previews={};self.registry_dirty=False;self.diagnostics_dirty=False
        self.video=None
        try:
            cfg=json.loads((self.state/'browser-video-transport.json').read_text(encoding='utf8'))
            if cfg.get('enabled') is True:
                sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'browser-full-rate-stage'))
                from browser_video_bridge import BrowserVideoBridge
                self.video=BrowserVideoBridge(self,cfg)
        except FileNotFoundError:pass
        self.projection_thread=threading.Thread(target=self.run_projections,name="browser-sensor-projection",daemon=True);self.projection_thread.start()
    def registry(self,force=False,db=None):
        with self.registry_lock:
            if not force and time.time()-self.last_registry<1:return
            self.last_registry=time.time()
            out=[]
            for src,doc,last in (db if db is not None else self.d).execute('SELECT id,doc,last FROM source ORDER BY id'):
                x=json.loads(doc);out.append({**x,'id':src,'lastReceivedAt':utc(last) if last else None,'status':'live' if last and time.time()-last<=5 else 'stale' if last else 'registered-no-media'})
            try:
                atomic(self.state/'browser-sensors.json',{'schema':1,'sources':out,'observedAt':utc(time.time())})
                self.outbox.registry_error=None
            except OSError as exc:
                # The registry is a projection, not the durable sample receipt.
                # Keep the old complete file; re-publish on the next registry
                # update. Never extend or synthesize verified freshness.
                self.last_registry=0
                self.outbox.registry_error=type(exc).__name__
                self.outbox.registry_failures+=1
            return out
    def queue_projection(self,preview=None,diagnostic=False):
        # Only UI projections are coalesced; every admitted packet still has its
        # exact immutable identity and full bytes in the existing durable outbox.
        with self.projection_lock:
            if preview is not None:self.latest_previews[preview[0]]=preview
            self.registry_dirty=True
            if diagnostic:self.diagnostics_dirty=True
        self.projection_wake.set()
    def run_projections(self):
        # Use a separate read connection, so a slow JSON reader/rename or
        # diagnostic projection cannot hold the ingestion transaction open.
        db=sqlite3.connect(self.hot[0]/'browser-sensor-receipts.sqlite',timeout=3)
        try:
            while not self.projection_stop.is_set():
                self.projection_wake.wait(.5);self.projection_wake.clear()
                with self.projection_lock:
                    previews=self.latest_previews;self.latest_previews={}
                    registry=self.registry_dirty;self.registry_dirty=False
                    diagnostics=self.diagnostics_dirty;self.diagnostics_dirty=False
                for src,preview in previews.items():
                    try:
                        if self.video is not None:self.video.sampled_preview(*preview)
                    except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
                        # If a newer committed frame exists it replaces the old
                        # projection; original accepted archive rows never change.
                        with self.projection_lock:self.latest_previews.setdefault(src,preview)
                if diagnostics:
                    try:
                        recent=[json.loads(x[0]) for x in db.execute('SELECT doc FROM diagnostic ORDER BY received DESC LIMIT 64')]
                        atomic(self.state/'browser-sensor-diagnostics.json',{'schema':1,'observedAt':utc(time.time()),'events':recent})
                    except (OSError,sqlite3.Error):
                        with self.projection_lock:self.diagnostics_dirty=True
                if registry or previews or self.outbox.registry_error:
                    try:
                        if self.registry(db=db) is None:
                            with self.projection_lock:self.registry_dirty=True
                    except (OSError,sqlite3.Error):
                        with self.projection_lock:self.registry_dirty=True
        finally:db.close()

    def register(self,viewer,caps):
        if not isinstance(caps,list) or not 1<=len(caps)<=8:raise ValueError('Select one to eight real capability descriptors')
        owner=sha(viewer.encode());result=[];keys=set()
        with self.d:
            for c in caps:
                key=c.get('key');kind=c.get('kind')
                if not isinstance(key,str) or not KEY.fullmatch(key) or key in keys or kind not in ('camera','microphone','display','speaker'):raise ValueError('Invalid capability')
                keys.add(key);src='browser-'+sha((viewer+'\0'+key).encode())[:24]
                doc={'key':key,'kind':kind,'transport':'paired-browser-e2e','clockSynchronization':'unverified','worldGeometryEligible':False}
                if kind=='camera':
                    if integer(c.get('width'),1,4096):doc['width']=c['width']
                    if integer(c.get('height'),1,4096):doc['height']=c['height']
                    if c.get('facingMode') in ('user','environment','left','right'):doc['facingMode']=c['facingMode']
                if kind=='microphone':
                    if integer(c.get('sampleRate'),8000,192000):doc['reportedSampleRate']=c['sampleRate']
                    if integer(c.get('channels'),1,8):doc['reportedChannels']=c['channels']
                    doc.update(sampleFormat='f32le',layout='interleaved',formatVerified=False)
                prior=self.d.execute('SELECT ownerHash,kind,doc FROM source WHERE id=?',(src,)).fetchone()
                if prior and prior[:2]!=(owner,kind):raise ValueError('Capability identity changed')
                if prior:
                    old=json.loads(prior[2])
                    if kind=='microphone' and old.get('formatVerified') is True:
                        doc.update({k:old[k] for k in ('sampleRate','channels','formatEpoch','formatVerified') if k in old})
                    if 'lastDiagnostic' in old:doc['lastDiagnostic']=old['lastDiagnostic']
                    if kind=='display' and 'surfaceRenderReceipt' in old:doc['surfaceRenderReceipt']=old['surfaceRenderReceipt']
                self.d.execute('INSERT INTO source VALUES(?,?,?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET doc=excluded.doc',(src,owner,key,kind,json.dumps(doc)))
                result.append({**doc,'sourceId':src})
        self.registry(force=True);return {'ok':True,'type':'registered','sources':result,'status':'registered-no-media'}
    def derivative(self,src,m,body,t,observed,pid):
        rate,ch,n,offset=(m[x] for x in ('sampleRate','channels','sampleCount','sampleTime'))
        epoch=m['epoch'];seq=m['sequence'];prior=self.d.execute('SELECT doc FROM audio_checkpoint WHERE source=?',(src,)).fetchone();prior=json.loads(prior[0]) if prior else None
        contiguous=prior and prior['epoch']==epoch and prior['nextNative']==offset and prior['sequence']+1==seq and prior['rate']==rate and prior['channels']==ch
        state=prior if contiguous else {'epoch':epoch,'generation':epoch+':'+str(seq),'sequence':seq-1,'nextNative':offset,'rate':rate,'channels':ch,'count':0,'nextEmit':15600,'derivedSeq':0,'rolling':'','resampler':None}
        raw=np.frombuffer(body,dtype='<f4').reshape(n,ch).mean(axis=1);mono=(np.clip(raw,-1,32767/32768)*32768).astype('<i2').tobytes()
        cv=state['resampler']
        if cv is not None:cv=(cv[0],tuple(tuple(x) for x in cv[1]))
        resampled,cv=audioop.ratecv(mono,2,1,rate,16000,cv)
        rolling=base64.b64decode(state['rolling']);data=rolling+resampled;start=state['count']-len(rolling)//2;end=state['count']+len(resampled)//2
        rows=[];next_emit=state['nextEmit'];derived_seq=state['derivedSeq'];stamp=observed/1e9;index=t
        while next_emit<=end:
            right=next_emit-start;window=data[(right-15600)*2:right*2]
            if len(window)!=31200:raise ValueError('Derived audio checkpoint inconsistent')
            index=math.nextafter(index,math.inf)
            meta={'source':src,'mediaType':'audio-window','observedAt':utc(stamp),'startAt':utc(stamp-15600/16000),'endAt':utc(stamp),'sampleRate':16000,'channels':1,'sampleFormat':'s16le','sampleCount':15600,'sha256':sha(window),'streamEpoch':state['generation'],'packetIdentity':pid+':derived:'+str(derived_seq),'archiveIndexUtc':index,'captureClock':{'streamEpoch':epoch,'sequence':derived_seq,'sampleEnd':next_emit,'nativeSampleEnd':offset+n,'receivedUtcNs':observed},'timeBasis':'Stateful continuous local 16 kHz mono derivative from original browser native PCM; exact derivative overlap counters; unsynchronized PC receipt anchor.'}
            meta['observation']=pcm_observation(src,src+':derived-16k',state['generation'],next_emit-15600,next_emit,16000,
                source_domain_id=src+':'+state['generation']+':derived-16k-samples',arrival_ns=observed,
                arrival_domain_id='box-utc-observed',evidence_id='sha256:'+meta['sha256'],capture_time=None,
                quality={'processingStage':'stateful-16k-mono-derivative','nativeStreamEpoch':epoch,'nativeSampleEnd':offset+n,
                         'derivedFromNativePacketIdentity':pid,'arrivalBasis':'last contributing native packet receipt'})
            rows.append((index,meta,window));next_emit+=7680;derived_seq+=1
        state.update(sequence=seq,nextNative=offset+n,count=end,nextEmit=next_emit,derivedSeq=derived_seq,rolling=base64.b64encode(data[-31200:]).decode(),resampler=cv)
        return rows,state
    def sample(self,viewer,m,body):
        self.timing_mark('sample.validate')
        src=m.get('sourceId');epoch=m.get('epoch');seq=m.get('sequence')
        if not isinstance(src,str) or not isinstance(epoch,str) or not UUID.fullmatch(epoch) or not integer(seq,0,2**53-1):raise ValueError('Invalid source stream identity')
        row=self.d.execute('SELECT ownerHash,kind,doc,last FROM source WHERE id=?',(src,)).fetchone()
        if not row or row[0]!=sha(viewer.encode()):raise ValueError('Source does not belong to this paired device')
        kind=row[1];doc=json.loads(row[2]);fmt=m.get('format');size=len(body)
        if not 0<size<=1_000_000 or not validnum(m.get('observedAtMs'),0,2**53-1) or not validnum(m.get('monotonicMs'),0,2**53-1):raise ValueError('Invalid capture receipt')
        if kind=='camera' and fmt=='jpeg':
            w,h=m.get('width'),m.get('height')
            if not integer(w,1,4096) or not integer(h,1,4096) or w*h>12_000_000:raise ValueError('Invalid image dimensions')
            with Image.open(io.BytesIO(body)) as im:
                if im.format!='JPEG' or im.size!=(w,h):raise ValueError('JPEG metadata mismatch')
                im.verify()
            media='video-frame';duration=0
            doc.update(width=w,height=h)
            if not doc.get('encodedVideo',{}).get('ready'):doc['transport']='paired-browser-e2e'
            extra={'width':w,'height':h,'sourceFrameWidth':w,'sourceFrameHeight':h,'input':'Unannotated browser camera JPEG; unregistered geometry'}
        elif kind=='microphone' and fmt=='f32le':
            rate,ch,count,offset=(m.get(x) for x in ('sampleRate','channels','sampleCount','sampleTime'))
            if not integer(rate,8000,192000) or not integer(ch,1,8) or not integer(count,1,32768) or not integer(offset,0,2**53-1) or len(body)!=4*count*ch:raise ValueError('PCM format mismatch')
            if not np.isfinite(np.frombuffer(body,dtype='<f4')).all():raise ValueError('Invalid native PCM')
            if doc.get('formatEpoch')==epoch and (doc.get('sampleRate')!=rate or doc.get('channels')!=ch):raise ValueError('Audio format changed within an epoch')
            doc.update(sampleRate=rate,channels=ch,formatEpoch=epoch,formatVerified=True)
            media='audio-native';duration=count/rate
            extra={'sampleRate':rate,'channels':ch,'sampleCount':count,'sampleFormat':'f32le','layout':'interleaved'}
        else:raise ValueError('This capability has no supported media ingress')
        pid=sha(canon([src,epoch,seq]));digest=sha(canon(m)+body)
        self.timing_mark('identity.select')
        with self.d:
            # Read archived and pending in the same SQLite snapshot. A concurrent
            # archive commit must not turn an ACK retry into another derivative.
            previous=self.d.execute('SELECT sha,t,observed_ns,accepted,EXISTS(SELECT 1 FROM browser_outbox o WHERE o.id=packet.id) FROM packet WHERE id=?',(pid,)).fetchone()
            if previous:
                if previous[0]!=digest:raise ValueError('Immutable sample identity conflict')
                t,observed,accepted,pending=previous[1:]
                if accepted or pending:
                    if self.outbox.registry_error:self.queue_projection()
                    return {'registryPending':self.outbox.registry_error is not None,'durability':'archive' if accepted else 'durable-ingress','archivePending':not bool(accepted),'ok':True,'type':'sample-receipt','sourceId':src,'epoch':epoch,'sequence':seq,'packetId':pid,'sha256':sha(body),'receivedAt':utc(observed/1e9),'duplicate':True}
            else:
                observed=time.time_ns();prior=self.d.execute('SELECT max(t) FROM packet WHERE source=?',(src,)).fetchone()[0]
                t=observed/1e9 if prior is None else max(observed/1e9,math.nextafter(prior,math.inf))
                self.timing_mark('identity.insert')
                self.d.execute('INSERT INTO packet VALUES(?,?,?,?,?,0)',(pid,src,digest,t,observed))
                self.timing_mark('identity.commit')
        self.timing_mark('capacity.cached')
        if t<time.time()-archive.WEEK:raise ValueError('Pending sample is older than retention')
        if self.capacity_snapshot is None or time.time()-self.capacity_at>5:
            self.timing_mark('capacity.probe')
            self.capacity_snapshot=ingress_spool.capacity(*self.hot);self.capacity_at=time.time()
        if self.capacity_snapshot['blocked']:
            self.outbox.capacity_error='configured-ingress-capacity'
            raise ValueError('Durable ingress capacity blocked')
        self.timing_mark('sample.metadata')
        instant=observed/1e9;clock={'streamEpoch':epoch,'sequence':seq,'browserObservedAtMs':m['observedAtMs'],'browserMonotonicMs':m['monotonicMs'],'receivedUtcNs':observed}
        if kind=='microphone':clock['sampleTime']=offset
        meta={**extra,'source':src,'mediaType':media,'observedAt':utc(instant),'startAt':utc(instant-duration),'endAt':utc(instant),'sha256':sha(body),'captureClock':clock,'archiveIndexUtc':t,'packetIdentity':pid,'worldGeometryEligible':False,'timeBasis':'Browser monotonic/UTC estimates and actual PC receipt preserved separately; no synchronized exposure or acoustic claim.'}
        if kind=='microphone':
            meta['observation']=pcm_observation(src,src+':native-pcm',epoch,offset,offset+count,rate,
                source_domain_id=src+':'+epoch+':native-samples',arrival_ns=observed,
                arrival_domain_id='box-utc-observed',evidence_id='sha256:'+meta['sha256'],capture_time=None,
                quality={'processingStage':'original-browser-native-pcm','packetIdentity':pid,
                         'browserClockDomainId':src+':'+epoch+':performance-now',
                         'browserMonotonicMs':m['monotonicMs'],'browserObservedAtMs':m['observedAtMs'],'channels':ch,
                         'channelIdentity':channel_observation(src,epoch,doc.get('reportedChannels'),ch,body),
                         'sourceClockIdentity':source_clock_observation(src,epoch,rate,offset,offset+count,m['monotonicMs'],m['observedAtMs'],observed)})
        self.timing_mark('sample.derivative')
        derived,state=self.derivative(src,m,body,t,observed,pid) if kind=='microphone' else ([],None)
        rows=[(t,meta,body),*derived]
        self.timing_mark('outbox.begin')
        with self.d:
            self.d.execute('BEGIN IMMEDIATE')
            self.timing_mark('outbox.put')
            self.outbox.put(pid,src,t,rows,self.capacity_snapshot)
            self.timing_mark('outbox.checkpoint')
            if state:self.d.execute('INSERT OR REPLACE INTO audio_checkpoint VALUES(?,?)',(src,json.dumps(state)))
            self.timing_mark('outbox.source-update')
            self.d.execute('UPDATE source SET last=?,doc=? WHERE id=?',(instant,json.dumps(doc),src))
            self.timing_mark('outbox.commit')
        self.timing_mark('projection.enqueue')
        self.outbox.wake.set()
        self.queue_projection((src,meta,body) if kind=='camera' and self.video is not None else None)
        return {'ok':True,'type':'sample-receipt','sourceId':src,'epoch':epoch,'sequence':seq,'packetId':pid,'sha256':sha(body),'receivedAt':utc(instant),'duplicate':False,'durability':'durable-ingress','archivePending':True,'registryPending':True,'archiveError':self.outbox.last_error,'derivedWindows':len(derived)}
    def diagnostic(self,viewer,m,body):
        self.timing_mark('diagnostic.validate')
        if body:raise ValueError('Diagnostics metadata only')
        owner=sha(viewer.encode());src=m.get('sourceId');kind=m.get('kind');event=m.get('event');capture=m.get('captureId')
        events={'capture-request','capture-granted','track-ended','track-muted','track-unmuted','capture-error','media-ack','transport-error','capture-first','format-change','capture-gap','capture-stopped','capture-reconnect','sharing-started'}
        if kind not in ('camera','microphone') or event not in events or (capture is not None and (not isinstance(capture,str) or not UUID.fullmatch(capture))):raise ValueError('Invalid diagnostic identity')
        row=None
        if src is not None:
            row=self.d.execute('SELECT ownerHash,kind,doc FROM source WHERE id=?',(src,)).fetchone()
            if not row or row[:2]!=(owner,kind):raise ValueError('Diagnostic source does not belong to paired device')
        doc={'sourceId':src,'kind':kind,'event':event,'captureId':capture,'receivedAt':utc(time.time()),'basis':'Authenticated browser-reported status; no raw media or device ID'}
        if validnum(m.get('observedAtMs'),0,2**53-1):doc['browserObservedAtMs']=m['observedAtMs']
        for k in ('trackEnabled','trackMuted'):
            if type(m.get(k)) is bool:doc[k]=m[k]
        for k,values in {'trackState':('live','ended'),'contextState':('running','suspended','closed','interrupted'),'errorName':('NotAllowedError','NotReadableError','NotFoundError','OverconstrainedError','AbortError','NotSupportedError','SecurityError','TypeError','Error'),'reason':('Permission declined','Capture device unavailable or busy','No matching capture device','Requested capture settings unavailable','Capture aborted','Capture feature unsupported','Audio transport backlog','Sensor receipt unavailable','Transport unavailable','Capture or transport error')}.items():
            if m.get(k) in values:doc[k]=m[k]
        for k in ('capturedFrames','acceptedFrames','callbackCount','pendingBatches','pendingFrames','unconfirmedFrames','gapFrames','droppedFrames','lastCallbackAt','lastAckAt','ackLatencyMs'):
            if validnum(m.get(k),0,2**53-1):doc[k]=m[k]
        if integer(m.get('sampleRate'),8000,192000):doc['sampleRate']=m['sampleRate']
        if integer(m.get('channels'),1,8):doc['channels']=m['channels']
        instant=time.time()
        self.timing_mark('diagnostic.insert')
        with self.d:
            self.d.execute('INSERT INTO diagnostic(ownerHash,source,kind,received,doc) VALUES(?,?,?,?,?)',(owner,src,kind,instant,json.dumps(doc)))
            self.timing_mark('diagnostic.source-update')
            if row:
                previous=json.loads(row[2]);previous['lastDiagnostic']=doc;self.d.execute('UPDATE source SET doc=? WHERE id=?',(json.dumps(previous),src))
            self.timing_mark('diagnostic.commit')
        self.timing_mark('diagnostic.projection-enqueue')
        self.queue_projection(diagnostic=True)
        return {'ok':True,'type':'sensor-diagnostic-ack','sourceId':src,'event':event,'receivedAt':doc['receivedAt']}
    def timing_begin(self,m):
        op=m.get('type') if isinstance(m,dict) else None
        cls=('pcm' if m.get('format')=='f32le' else 'camera') if op=='sample' else 'diagnostic' if op=='sensor-diagnostic' else 'control'
        now=time.perf_counter_ns()
        with self.timing_lock:self.timing_active=dict(kind=cls,begin=now,stage='dispatch',stageAt=now,spans=[])
    def timing_mark(self,stage):
        now=time.perf_counter_ns()
        with self.timing_lock:
            t=self.timing_active
            if t is None:return
            t['spans'].append({'stage':t['stage'],'ms':round((now-t['stageAt'])/1e6,3)})
            t['stage']=stage;t['stageAt']=now
    def timing_end(self,error=None):
        now=time.perf_counter_ns()
        with self.timing_lock:
            t=self.timing_active
            if t is None:return
            t['spans'].append({'stage':t['stage'],'ms':round((now-t['stageAt'])/1e6,3)})
            self.timing_recent.append(dict(kind=t['kind'],ms=round((now-t['begin'])/1e6,3),spans=t['spans'],errorType=type(error).__name__ if error else None,sqliteCode=getattr(error,'sqlite_errorcode',None) if error else None))
            self.timing_recent=self.timing_recent[-4:];self.timing_active=None
    def timing_snapshot(self):
        now=time.perf_counter_ns()
        with self.timing_lock:
            t=self.timing_active
            active=None if t is None else dict(kind=t['kind'],stage=t['stage'],ageMs=round((now-t['begin'])/1e6,3),stageMs=round((now-t['stageAt'])/1e6,3),spans=list(t['spans']))
            return dict(active=active,recent=list(self.timing_recent),maintenance=self.maintenance_state)
    def execute(self,viewer,m,body):
        self.timing_begin(m);error=None
        try:return self._execute(viewer,m,body)
        except BaseException as exc:error=exc;raise
        finally:self.timing_end(error)

    def _execute(self,viewer,m,body):
        if not isinstance(viewer,str) or not UUID.fullmatch(viewer) or not isinstance(m,dict):raise ValueError('Invalid paired identity')
        if m.get('type') in ('video-capabilities','video-offer','video-status','video-stop','read-video-capabilities','read-video-offer','read-video-status','read-video-stop','surface-render-receipt'):
            if self.video is not None:return self.video.execute(viewer,m,body)
            if m.get('type')=='read-video-capabilities' and not body:return {'ok':True,'type':'read-video-capabilities','available':False}
            if m.get('type')=='video-capabilities' and not body:return {'ok':True,'type':'video-capabilities','webRtcVideo':False,'audioTransport':'paired-browser-native-pcm'}
            raise ValueError('Full-rate browser media not enabled')
        self.timing_mark('engine.lock-wait')
        with self.lock:
            self.timing_mark('engine.dispatch')
            if m.get('type')=='sensor-diagnostic':return self.diagnostic(viewer,m,body)
            if m.get('type')=='register' and not body:return self.register(viewer,m.get('capabilities'))
            if m.get('type')=='sample':return self.sample(viewer,m,body)
            raise ValueError('Unsupported sensor operation')
    def maintenance_status(self,stage,**fields):
        self.maintenance_state=dict(stage=stage,startedMs=round(time.time()*1000),**fields)
    def prune_receipts(self,db,cutoff,batch=256):
        # Reuse the existing packet_time(source,t) index, not a global table
        # scan. Discover even historical/orphan source keys using indexed
        # keyset jumps. Newly inserted packets cannot be older than cutoff.
        packets=diagnostics=0
        source=db.execute('SELECT source FROM packet ORDER BY source LIMIT 1').fetchone()
        while source and not self.projection_stop.is_set():
            src=source[0]
            while not self.projection_stop.is_set():
                ids=db.execute('SELECT id FROM packet WHERE source=? AND t<? AND accepted=1 ORDER BY t LIMIT ?',(src,cutoff,batch)).fetchall()
                if not ids:break
                # No ingest lock; read only eligible IDs first, then an actual
                # bounded transaction. Recheck accepted and original cutoff.
                with db:
                    for (pid,) in ids:
                        packets+=db.execute('DELETE FROM packet WHERE id=? AND accepted=1 AND t<?',(pid,cutoff)).rowcount
            source=db.execute('SELECT source FROM packet WHERE source>? ORDER BY source LIMIT 1',(src,)).fetchone()
        while not self.projection_stop.is_set():
            ids=db.execute('SELECT id FROM diagnostic WHERE received<? ORDER BY received LIMIT ?',(cutoff,batch)).fetchall()
            if not ids:break
            with db:
                for (did,) in ids:
                    diagnostics+=db.execute('DELETE FROM diagnostic WHERE id=? AND received<?',(did,cutoff)).rowcount
        return packets,diagnostics
    def migrate(self):
        # Background maintenance owns a separate connection. Never hold the
        # live ingress lock for filesystem migration or receipt retention.
        db=sqlite3.connect(self.hot[0]/'browser-sensor-receipts.sqlite',timeout=3)
        db.execute('PRAGMA synchronous=FULL')
        try:
            while not self.projection_stop.is_set():
                try:
                    self.maintenance_status('archive-migration')
                    sources=[x[0] for x in db.execute('SELECT id FROM source')]
                    migrationStart=time.perf_counter_ns();migrationResults={};priorityResults=[]
                    for src in sources:
                        try:
                            # Receipt database queries stay at normal priority.
                            earliest=db.execute('SELECT min(t) FROM browser_outbox WHERE source=?',(src,)).fetchone()[0]
                            with cold_io_background() as priority:
                                self.maintenance_status('archive-migration',coldIoPriority=dict(priority),migrationResults=dict(migrationResults))
                                result=ingress_spool.migrate_one(self.state,src,now=min(time.time(),earliest) if earliest else None)
                                status=result.get('status','unknown');migrationResults[status]=migrationResults.get(status,0)+1
                                cold=archive.source_shard(self.cold,src);archive.expire(cold/'cold-ingress',time.time())
                            priorityResults.append(dict(priority))
                        except (OSError,ValueError,sqlite3.Error):
                            migrationResults['exception']=migrationResults.get('exception',0)+1
                    migrationMs=round((time.perf_counter_ns()-migrationStart)/1e6,3)
                    prioritySummary={'supported':os.name=='nt','entered':sum(x['entered'] for x in priorityResults),'restored':sum(x['restored'] is True for x in priorityResults),'entryFailures':sum(x['supported'] and not x['entered'] for x in priorityResults),'exitFailures':sum(x['restored'] is False for x in priorityResults)}
                    start=time.perf_counter_ns();self.maintenance_status('indexed-retention',migrationMs=migrationMs,migrationResults=migrationResults,coldIoPriority=prioritySummary)
                    packets,diagnostics=self.prune_receipts(db,time.time()-archive.WEEK)
                    self.maintenance_status('idle',pruneMs=round((time.perf_counter_ns()-start)/1e6,3),deletedPackets=packets,deletedDiagnostics=diagnostics,migrationMs=migrationMs,migrationResults=migrationResults,coldIoPriority=prioritySummary)
                except sqlite3.Error as exc:
                    self.maintenance_status('retry-next-existing-cycle',sqliteCode=getattr(exc,'sqlite_errorcode',None))
                self.projection_stop.wait(60)
        finally:db.close()

    def close(self):
        self.projection_stop.set();self.projection_wake.set();self.projection_thread.join(timeout=2)
        if self.video:self.video.close()
        self.outbox.close();self.d.close()
MEDIA_CONTROL_OPERATIONS=frozenset(('video-capabilities','video-offer','video-status','video-stop','read-video-capabilities','read-video-offer','read-video-status','read-video-stop','surface-render-receipt'))
def run_worker_protocol(engine,lines,reply):
    # Only one active media request; ordered ingest remains independently served.
    lock=threading.Lock();media_busy=threading.Lock()
    def send(req,result):
        with lock:reply({'id':req['id'],'lane':req['lane'],'reply':result})
    def process(req,body,media=False):
        try:
            result=engine._execute(req['viewerId'],req['meta'],body) if media else engine.execute(req['viewerId'],req['meta'],body)
        except (ValueError,TypeError,KeyError,OSError,sqlite3.Error) as e:result={'ok':False,'error':str(e)[:160]}
        except Exception:
            if not media:raise
            result={'ok':False,'error':'Sensor media control unavailable'}
        try:send(req,result)
        finally:
            if media:media_busy.release()
    # The pipe must keep reading a media renewal while the preceding
    # ordered operation waits on durable storage. Existing v2 sends at
    # most one request in each lane; keep that bound and the same thread
    # for all ordered writes. Never dispatch an unauthenticated new lane.
    import queue
    ordered=queue.Queue(maxsize=1)
    def pump():
        try:
            for line in lines:
                req=None
                try:
                    if len(line)>1_400_000:raise ValueError('Request too large')
                    req=json.loads(line);body=base64.b64decode(req.get('body',''),validate=True)
                    if type(req.get('id')) is not int or req['id']<1 or req.get('lane') not in ('media','ingest') or not isinstance(req.get('meta'),dict):raise ValueError('Invalid worker request')
                    if (req['lane']=='media')!=(req['meta'].get('type') in MEDIA_CONTROL_OPERATIONS):raise ValueError('Invalid worker lane')
                    if req['lane']=='media':
                        if not media_busy.acquire(blocking=False):send(req,{'ok':False,'error':'Media control busy'});continue
                        threading.Thread(target=process,args=(req,body,True),daemon=True,name='browser-media-control').start()
                    else:ordered.put((req,body))
                except (ValueError,TypeError,KeyError,OSError,sqlite3.Error) as e:
                    if isinstance(req,dict) and 'id' in req and 'lane' in req:send(req,{'ok':False,'error':str(e)[:160]})
                    else:raise
        except BaseException as exc:
            ordered.put(exc)
        finally:
            ordered.put(None)
    reader=threading.Thread(target=pump,name='browser-control-input',daemon=True)
    reader.start()
    while True:
        item=ordered.get()
        if item is None:break
        if isinstance(item,BaseException):raise item
        process(*item)
    reader.join()
    # At EOF there can be one in-flight media response.
    with media_busy:pass

def main():
    state=Path(sys.argv[1]);engine=Ingest(state);threading.Thread(target=engine.migrate,daemon=True).start()
    print(json.dumps({"type":"worker-ready","version":2},separators=(",",":")),flush=True)
    run_worker_protocol(engine,sys.stdin.buffer,lambda result:print(json.dumps(result,separators=(',',':')),flush=True))
if __name__=='__main__':main()



