"""Bridge existing owner-authenticated Ingest to full-rate media registry and archive.
Deploy only with an explicitly configured dedicated MediaMTX and paired UI.
"""
import hashlib,json,math,sqlite3,sys,threading,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'question-loop-stage'))
sys.path.insert(0,str(HERE.parent/'native-camera-stage'))
sys.path.insert(0,str(HERE.parent/'question-loop-stage'/'remote-microphones'))
import sensor_archive as archive,ingress_spool,external_camera_ring
from browser_whip import Controller
from browser_whep import Receiver
from kiosk_surface_registry import resolver
from camera_receipts import CameraReceipts
from rolling_encoded_store import RollingEncodedStore
from packet_reader import PacketReader

# A detail publication is local, ephemeral and never a second archival source.
# The existing Controller still owns SDP validation, local MediaMTX allocation
# and deletion, exact viewer authorization, source enrollment and media lifetime.
from datetime import datetime,timezone
from browser_whip import ID,EPOCH,http as whip_http

class _NoArchive:
    def close(self):pass

class SelectedCameraRoi:
    def __init__(self,bridge,config):
        self.bridge=bridge
        self.control=Controller(authorize=bridge.authorize,decoder=lambda *_:_NoArchive(),
            whip_port=config['whipPort'],api_port=config['apiPort'],rtsp_port=config['rtspPort'],
            enabled=config.get('enabled') is True)
        self.output=bridge.state/'selected-camera-roi-ready.json'
        self.request=bridge.state/'selected-camera-roi.json'
        self.lock=threading.RLock()
        self.active=None
        self.selected=None
        self.sizes={}

    def geometry(self,viewer,message):
        src,epoch=message['sourceId'],message['epoch']
        size=message.get('sourceSize')or{}
        if not isinstance(size,dict):return
        w,h=size.get('width'),size.get('height')
        if not all(type(n)is int and n>0 for n in (w,h)):return
        # Only called on a normal successful video-status response.
        key=(hashlib.sha256(viewer.encode()).hexdigest(),src,epoch)
        with self.lock:
            self.sizes[src]=(key,w,h,time.monotonic())
            doc=dict(resource=src,epoch=epoch,sourceWidth=w,sourceHeight=h,
                     observedAt=datetime.now(timezone.utc).isoformat())
            atomic(self.output.parent/'selected-camera-sizes'/f'{src}.json',doc)
            if self.active and self.active['key']==key and self.active['size']!=(w,h):self._end()

    def _selection(self,key):
        _,src,epoch=key
        cfg=self.bridge.config
        if not cfg.get('enabled') or src not in cfg.get('dualCameraTrialIds',[]):return
        shape=self.sizes.get(src)
        if not shape or shape[0]!=key or time.monotonic()-shape[3]>5:return
        with self.bridge.controller.lock:
            wide=self.bridge.controller.sessions.get(key)
            if wide is None or wide.decoder.receipt().get('ready')is not True:return
        try:
            request=json.loads(self.request.read_bytes())
            if request.get('resource')!=src or request.get('epoch')!=epoch:return
            if not isinstance(request['revision'],str) or not request['revision']:return
            stamp=datetime.fromisoformat(request['observedAt'].replace('Z','+00:00'))
            if stamp.tzinfo is None:return
            age=time.time()-stamp.timestamp()
            if age<-.5 or age>=2.5:return
            x,y,span=[request[k]for k in ('x','y','span')]
            if not all(type(v)in(int,float) and 0<=v<=1 for v in (x,y,span)) or not span:return
            selection=dict(x=x,y=y,span=span,revision=request['revision'])
            # A new rectangle is a new revision, never retarget a peer in place.
            signature=(key,selection['revision'])
            if self.selected and self.selected[0]==signature:selection=self.selected[1]
            else:self.selected=(signature,selection)
            return selection,int(1000*min(2.5,2.5-age)),shape[1:3]
        except (OSError,AttributeError,ValueError,TypeError,KeyError,OverflowError):return

    @staticmethod
    def _rectangle(selection,size):
        w,h=size
        pixels=max(1,math.floor(selection['span']*min(w,h)+.5))
        def origin(q,n):return max(0,min(n-pixels,math.floor(q*n-pixels/2+.5)))
        l,t=origin(selection['x'],w),origin(selection['y'],h)
        return dict(sourceWidth=w,sourceHeight=h,left=l,top=t,size=pixels,outputSize=min(720,pixels),
                    rect=[l/w,t/h,pixels/w,pixels/h])

    def _end(self):
        if not self.active:return
        self.active=None
        try:self.output.unlink(missing_ok=True)
        except OSError:pass
        self.control.close()

    def wide_closed(self,src,epoch):
        with self.lock:
            if self.active and self.active['key'][1:]==(src,epoch):self._end()
            if self.sizes.get(src,((),))[0][1:]==(src,epoch):self.sizes.pop(src,None)

    def close(self):
        with self.lock:self._end()

    def _expire(self):
        a=self.active
        if not a:return
        state=self._selection(a['key'])
        if (not state or state[0]!=a['selection'] or state[2]!=a['size']
            or time.monotonic()-a['last']>2.5):self._end()

    def expire(self):
        with self.lock:self._expire()

    def _ready(self,pub):
        # Never expose a pending offer, a stale geometry or a media URL in the
        # sensor response. The path is a local receipt consumed by the director.
        record=self.control.sessions.get(pub['key'])
        if not record:return
        try:
            body,_=whip_http('GET',self.control.api,'/v3/paths/get/'+record.path)
            s=json.loads(body)
            if (s.get('name')!=record.path or s.get('ready') is not True
                or s.get('tracks')not in (['VP8'],['H264'],['VP9'],['AV1'])):return
            current=self._selection(pub['key'])
            if not current or current[0]!=pub['selection'] or current[2]!=pub['size']:return
            _,src,epoch=pub['key']
            doc=dict(resource=src,epoch=epoch,revision=pub['selection']['revision'],
                     generation=pub['generation'],path=record.path,
                     rtspPort=self.bridge.config['rtspPort'],whepPort=self.bridge.config['whipPort'],
                     observedAt=datetime.now(timezone.utc).isoformat(),ready=True,**pub['geometry'])
            atomic(self.output,doc)
        except (OSError,ValueError,AttributeError,TypeError):return

    def execute(self,viewer,m,body):
        src=m.get('sourceId');epoch=m.get('epoch');detail=m.get('selectedRoi')
        if body or not isinstance(detail,dict) or not isinstance(src,str) or not ID.fullmatch(src) or not isinstance(epoch,str) or not EPOCH.fullmatch(epoch):raise ValueError('Invalid detail request')
        owner=hashlib.sha256(viewer.encode()).hexdigest()
        key=(owner,src,epoch);op=detail.get('op');generation=detail.get('generation')
        empty=dict(type='selected-roi',ok=True,resource=src,epoch=epoch,selection=None,ttlMs=0)
        with self.lock:
            if not self.bridge.authorize(viewer,src):
                if self.active and self.active['key']==key:self._end()
                raise ValueError('Camera no longer enrolled')
            self._expire()
            if op=='stop':
                if self.active and self.active['key']==key and self.active['generation']==generation:self._end()
                return empty
            state=self._selection(key)
            if not state:return empty
            selection,ttl,size=state
            if op=='poll':
                reply={**empty,'selection':selection,'ttlMs':ttl}
                if self.active and self.active['key']==key and self.active['generation']==generation:
                    self.active['last']=time.monotonic()
                    reply['generation']=generation
                    self._ready(self.active)
                return reply
            if op!='offer' or self.active or not isinstance(generation,str) or not EPOCH.fullmatch(generation) or selection['revision']!=detail.get('revision'):return empty
            geometry=self._rectangle(selection,size)
            actual=detail.get('geometry')
            if not isinstance(actual,dict) or any(actual.get(k)!=v for k,v in geometry.items() if k!='rect'):raise ValueError('Crop geometry changed')
            reply=self.control.execute(viewer,dict(type='video-offer',sourceId=src,epoch=epoch,sdp=detail.get('sdp')))
            if not reply.get('ok'):return empty
            self.active=dict(key=key,selection=selection,generation=generation,geometry=geometry,size=size,last=time.monotonic())
            self._expire()
            if not self.active:return empty
            return {**empty,'revision':selection['revision'],'generation':generation,'sdp':reply['sdp']}

def camera_profile(config,source):
    # Trial is per enrolled sensor, not device type or a room-specific code path.
    profile=config.get('dualCameraProfiles',{}).get(source,{})
    return {'maxBitrate':profile.get('liveMaxBitrate',config.get('liveMaxBitrate',800000)),
            'maxFramerate':profile.get('liveMaxFramerate',config.get('liveMaxFramerate',30)),
            'sampleWidth':profile.get('sampleWidth',config.get('sampleWidth',640)),
            'sampleQuality':profile.get('sampleQuality',config.get('sampleQuality',.55))}
def atomic(path,doc):
    path.parent.mkdir(parents=True,exist_ok=True);t=path.with_suffix('.tmp');t.write_text(json.dumps(doc,separators=(',',':'),allow_nan=False),encoding='utf8');t.replace(path)
class BrowserVideoBridge:
    def __init__(self,engine,config):
        self.engine=engine;self.config=config;self.state=engine.state;self.closed=threading.Event();self.last={};self.last_archive={};self.cap=None;self.cap_at=0;self.lock=threading.RLock()
        self.cameras=CameraReceipts(self.state,config,external_camera_ring.put);self.encodedStores={};self.activeEpochs={}
        self.controller=Controller(authorize=self.authorize,decoder=self.decoder,whip_port=config['whipPort'],api_port=config['apiPort'],rtsp_port=config['rtspPort'],enabled=config.get('enabled') is True)
        self.roi=SelectedCameraRoi(self,config)
        self.reader=Receiver(resolve=resolver(self.state,authorize_viewer=self.authorize_display,api_port=config['apiPort']),whip_port=config['whipPort'],on_receipt=self.render_receipt)
        self.preview=preview(self,config['previewPort']);self.preview_worker=threading.Thread(target=self.preview.serve_forever,daemon=True);self.preview_worker.start()
        self.watch=threading.Thread(target=self.watchdog,daemon=True);self.watch.start()
    def authorize(self,viewer,source):
        # Read the exact current committed owner through the same WAL without
        # waiting on a microphone/JPEG writer. No cached owner or trust in the
        # browser source ID. A database error still fails the request.
        from contextlib import closing
        file=(self.engine.hot[0]/'browser-sensor-receipts.sqlite').resolve()
        with closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True)) as db:
            row=db.execute('SELECT ownerHash,kind FROM source WHERE id=?',(source,)).fetchone()
        return bool(row and row[0]==hashlib.sha256(viewer.encode()).hexdigest() and row[1]=='camera')
    def authorize_display(self,viewer,display):
        with self.engine.lock:
            row=self.engine.d.execute('SELECT ownerHash,kind FROM source WHERE id=?',(display,)).fetchone()
        return bool(row and row[0]==hashlib.sha256(viewer.encode()).hexdigest() and row[1]=='display')
    def render_receipt(self,viewer,display,receipt):
        if not self.authorize_display(viewer,display):raise ValueError('Display owner changed')
        with self.engine.lock,self.engine.d:
            row=self.engine.d.execute('SELECT doc FROM source WHERE id=?',(display,)).fetchone();doc=json.loads(row[0]);doc['surfaceRenderReceipt']=receipt
            self.engine.d.execute('UPDATE source SET doc=?,last=? WHERE id=?',(json.dumps(doc),receipt['receivedAtMs']/1000,display));self.engine.registry(force=True)
    def execute(self,viewer,m,body):
        if m.get('type','').startswith('read-video-') or m.get('type')=='surface-render-receipt':return self.reader.execute(viewer,m,body)
        op=m.get('type');src=m.get('sourceId')
        if op in ('video-capabilities','video-offer'):
            allowed=src in self.config.get('dualCameraTrialIds',[]) and self.authorize(viewer,src)
        if op=='video-capabilities':
            ready=allowed and self.controller.ready()
            return {'ok':True,'type':'video-capabilities','sourceId':src,'webRtcVideo':bool(ready),'selectedRoi':bool(ready),'encodedEnrolled':bool(allowed and self.config.get('enabled') is True),'mode':'encoded-plus-jpeg' if ready else 'sampled-only',**camera_profile(self.config,src)}
        if op=='video-offer' and not allowed:raise ValueError('Source not enrolled in current encoded-camera trial')
        if op=='video-status' and 'selectedRoi' in m:return self.roi.execute(viewer,m,body)
        result=self.controller.execute(viewer,m,body)
        if result.get('ok'):
            if op=='video-stop':self.roi.wide_closed(src,m['epoch'])
            if op=='video-status' and 'sourceSize'in m:
                try:self.roi.geometry(viewer,m)
                except (OSError,ValueError):pass
        return result
    def sync_source(self,src,record):
        with self.engine.lock,self.engine.d:
            row=self.engine.d.execute('SELECT doc,last FROM source WHERE id=? AND kind=?',(src,'camera')).fetchone()
            if not row:return
            doc=json.loads(row[0]);sample=record.get('sampledImage');encoded=record.get('encodedVideo')
            doc.update(transport=record['transport'],sampledImage=sample,encodedVideo=encoded,width=record.get('width'),height=record.get('height'))
            # Sample and encoded freshness are independently preserved in the doc.
            previous=float(row[1] or 0);last=previous
            if encoded and encoded.get('ready') is True:
                try:from datetime import datetime;last=max(last,datetime.fromisoformat(encoded['observedAt']).timestamp())
                except (KeyError,ValueError,TypeError):pass
            self.engine.d.execute('UPDATE source SET doc=?,last=? WHERE id=?',(json.dumps(doc),last,src))
        project=getattr(self.engine,'queue_projection',None)
        if callable(project):project()
        else:
            with self.engine.lock:self.engine.registry()
    def watchdog(self):
        while not self.closed.wait(1):self.watch_once()
    def watch_once(self):
        errors=[]
        def attempt(label,fn):
            try:return fn()
            except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as e:
                errors.append({'scope':label,'error':type(e).__name__});return None
        attempt('camera-expiry',self.controller.expire);attempt('viewer-expiry',self.reader.expire);attempt('detail-expiry',self.roi.expire)
        with self.controller.lock:sessions=list(self.controller.sessions.values())
        active={}
        for s in sessions:
            active[s.source]=s.epoch
            def update(s=s):
                r=s.decoder.receipt();stats=s.sender_stats
                if stats and 0<=time.time_ns()/1e6-stats['receivedAtMs']+stats.get('collectionAgeMs',0)<=5000:r={**r,'senderStats':stats}
                record=self.cameras.encoded(s.source,s.epoch,s.path,r);self.sync_source(s.source,record)
            attempt(s.source,update)
        for src,epoch in list(self.activeEpochs.items()):
            if src not in active:
                # Retain retry cursor until stopped-state projection succeeds.
                def mark(src=src,epoch=epoch):
                    self.sync_source(src,self.cameras.stopped(src,epoch));return True
                if not attempt(src,mark):active[src]=epoch
        self.activeEpochs=active
        for src,store in list(self.encodedStores.items()):attempt(src,store.expire)
        if errors:
            attempt('watchdog-diagnostic',lambda:atomic(self.state/'browser-video-watchdog-error.json',{'schema':1,'observedAtMs':time.time_ns()/1e6,'errors':errors[:8]}))
    def sampled_preview(self,source,m,body):
        record=self.cameras.sampled(source,m,body);self.last[source]=(m,len(body));self.sync_source(source,record)
    def decoder(self,source,epoch,path,url):
        # Constrained exact paired ID, path rooted below configured dedicated D spool.
        if source not in self.config.get('dualCameraTrialIds',[]):raise ValueError('Nontrial source')
        store=self.encodedStores.get(source)
        if store is None:
            root=Path(self.config['encodedRollingRoot'])/source
            store=RollingEncodedStore(root,self.config['encodedMaxBytesPerSource'],self.config['encodedRetentionSeconds']);self.encodedStores[source]=store
        return PacketReader(source,epoch,path,url,store)
    def close(self):
        self.closed.set();self.roi.close();self.reader.close();self.controller.close();self.watch.join(timeout=2);self.preview.shutdown();self.preview.server_close();self.preview_worker.join(timeout=2)
        for source in list(self.last):external_camera_ring.close(source)

def preview(bridge,port):
    """Generic loopback-only broker for the existing Station preview contract."""
    import re
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            match=re.fullmatch(r'/v1/camera/(browser-[0-9a-f]{24})/(latest|status)',self.path)
            if not match or self.client_address[0]!='127.0.0.1' or self.headers.get('Host')!=f'127.0.0.1:{port}':self.send_error(404);return
            source,kind=match.groups()
            try:
                p=bridge.state/'local-camera-sensors'/(source+'.json');record=json.loads(p.read_text(encoding='utf8'))
                if record.get('id')!=source or record.get('transport') not in ('paired-browser-dual','paired-browser-e2e'):raise ValueError('inactive')
                if kind=='status':
                    body=json.dumps(record,separators=(',',':')).encode();content='application/json';headers={}
                else:
                    row=external_camera_ring.latest(source)
                    if not row:raise ValueError('no fresh frame')
                    _,m,body=row;c=m['captureClock'];content='image/jpeg';headers={'X-Housebot-Source':source,'X-Housebot-Observed-At':m['observedAt'],'X-Housebot-Frame-Sha256':m['sha256'],'X-Housebot-Frame-Version':f"{c['streamEpoch']}:{c['sequence']}:{m['sha256']}",'X-Housebot-Width':m['width'],'X-Housebot-Height':m['height'],'X-Housebot-World-Geometry-Eligible':'false'}
            except (OSError,ValueError,KeyError):self.send_error(503);return
            self.send_response(200);self.send_header('Content-Type',content);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','private,no-store');self.send_header('X-Content-Type-Options','nosniff')
            for k,v in headers.items():self.send_header(k,str(v))
            self.end_headers()
            try:self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError):pass
    return ThreadingHTTPServer(('127.0.0.1',port),Handler)




