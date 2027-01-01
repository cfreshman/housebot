"""Dedicated enrolled native camera receiver: actual sampled JPEG, no geometry inference."""
import argparse,base64,hashlib,http.server,io,json,math,os,re,socket,ssl,sys,time,threading
from pathlib import Path
from datetime import datetime,timezone
from PIL import Image
root=Path(__file__).resolve().parent.parent/'question-loop-stage'
sys.path.insert(0,str(root));sys.path.insert(0,str(root/'remote-microphones'))
import sensor_archive as archive,ingress_spool
from relay_spool import packet_identity
from ingest_journal import Journal
import external_camera_ring as live_ring
SAFE=re.compile(r'^[a-z][a-z0-9-]{0,63}$');UUID=re.compile(r'^[0-9a-f-]{36}$')
LIMIT=4_500_000
def utc(t):
    from datetime import datetime,timezone
    return datetime.fromtimestamp(t,timezone.utc).isoformat()
def hashbytes(x):return hashlib.sha256(x).hexdigest()
def number(x,lo,hi):return type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi
def integer(x,lo,hi):return type(x)is int and lo<=x<=hi
class CameraIngest:
    def __init__(self,state,source,uid,*,display_name=None,archive_width=None,archive_quality=75,preview_port=None):
        if not SAFE.fullmatch(source) or not isinstance(uid,str) or not uid:raise ValueError('Invalid enrollment')
        self.state=Path(state);self.source=source;self.uid=uid;self.display_name=display_name or source;self.archive_width=archive_width;self.archive_quality=archive_quality;self.preview_port=preview_port;self.hot=archive.spool_policy(self.state);self.cold=archive.policy(self.state)
        if self.hot is None or self.cold is None:raise ValueError('Seven-day durable archive not configured')
        if archive_width is not None and (not integer(archive_width,160,1920) or not integer(archive_quality,30,95)):raise ValueError('Invalid explicit archive JPEG plan')
        self.writer=archive.PartitionWriter();self.journal=Journal(archive.source_shard(self.hot[0],source)/'camera-receipts.sqlite')
        self.lock=threading.RLock();self.capacity_at=0;self.cap=None;self.last_status=0
    def validate(self,env):
        p=env['packet'];pid,sha,_=packet_identity(p)
        if env.get('packetId')!=pid or env.get('packetSha256')!=sha or p.get('source')!=self.source or p.get('deviceUid')!=self.uid or p.get('kind')!='jpeg' or p.get('format')!='jpeg':raise ValueError('Peer/source/device or immutable identity mismatch')
        if not UUID.fullmatch(p.get('epoch','')) or not integer(p.get('sequence'),0,2**53-1):raise ValueError('Invalid camera epoch/counter')
        w,h=p.get('width'),p.get('height')
        if not integer(w,1,4096) or not integer(h,1,4096) or w*h>12_000_000:raise ValueError('Invalid image dimensions')
        if not integer(p.get('ptsValue'),-2**63,2**63-1) or not integer(p.get('ptsTimescale'),1,2**31-1) or not integer(p.get('hostMonotonicNs'),0,2**64-1) or not number(p.get('hostObservedAtMs'),0,2**53-1):raise ValueError('Invalid camera clock')
        b=base64.b64decode(p['body'],validate=True)
        if not 0<len(b)<=350000:raise ValueError('JPEG packet size')
        with Image.open(io.BytesIO(b)) as image:
            if image.format!='JPEG' or image.size!=(w,h):raise ValueError('JPEG format/dimensions mismatch')
            image.verify()
        return (pid,sha,p,b)
    def status(self,meta,n,archived,archive_size):
        root=self.state/'local-camera-sensors';root.mkdir(exist_ok=True)
        path=root/(self.source+'.json');tmp=path.with_suffix('.tmp')
        x={'schema':1,'id':self.source,'kind':'camera','displayName':self.display_name,'transport':'enrolled-native-mtls','deviceUid':self.uid,'width':meta['width'],'height':meta['height'],'lastReceivedAt':meta['observedAt'],'lastSequence':meta['captureClock']['sequence'],'streamEpoch':meta['captureClock']['streamEpoch'],'lastFrameSha256':meta['sha256'],'lastFrameBytes':n,'archiveWidth':archived['width'],'archiveHeight':archived['height'],'archiveFrameBytes':archive_size,'archiveJpegQuality':self.archive_quality if self.archive_width else None,'liveOriginalRingSeconds':30,'localPreviewPort':self.preview_port,'sampleTargetHz':2,'worldGeometryEligible':False,'clockSynchronization':'unverified','retentionSeconds':archive.WEEK}
        try:
            status_path=Path(__file__).with_name("live-video-stage.json")
            if status_path.exists():
                video=json.loads(status_path.read_text())
                if video.get("id")==self.source and video.get("ready") is True:
                    if abs((datetime.now(timezone.utc)-datetime.fromisoformat(video["observedAt"])).total_seconds())<3:x["encodedVideo"]=video
        except (ValueError,OSError,KeyError):pass
        try:tmp.write_text(json.dumps(x),encoding='utf8');os.replace(tmp,path)
        except OSError:pass
    def batch(self,envelopes):
        if not 1<=len(envelopes)<=8:raise ValueError('Invalid batch count')
        items=[self.validate(e) for e in envelopes]
        if len(set(x[0] for x in items))!=len(items):raise ValueError('Duplicate packet ID in batch')
        bodies={x[0]:x[3] for x in items}
        with self.lock:
            retries={i for i,_,_,_ in items if self.journal.d.execute('SELECT accepted FROM receipt WHERE id=? AND accepted=0',(i,)).fetchone()}
            rows=self.journal.prepare([(i,s,p) for i,s,p,b in items])
            pending=[];live=[];latest=None;recovered=False
            for pid,sha,p,t,accepted,ns in rows:
                if accepted:continue
                if t<time.time()-archive.WEEK:raise ValueError('Pending frame beyond retention')
                body=bodies[pid];h=hashbytes(body);at=ns/1e9
                m={'source':self.source,'mediaType':'video-frame','observedAt':utc(at),'startAt':utc(at),'endAt':utc(at),'width':p['width'],'height':p['height'],'sourceFrameWidth':p['width'],'sourceFrameHeight':p['height'],'sha256':h,'packetIdentity':pid,'wirePacketSha256':sha,'archiveIndexUtc':t,'captureClock':{'streamEpoch':p['epoch'],'sequence':p['sequence'],'ptsValue':p['ptsValue'],'ptsTimescale':p['ptsTimescale'],'hostMonotonicNs':p['hostMonotonicNs'],'hostObservedAtMs':p['hostObservedAtMs'],'receivedUtcNs':ns},'input':'Unannotated sampled native camera JPEG; geometry unregistered','worldGeometryEligible':False,'timeBasis':'Original AVFoundation presentation clock and host monotonic time retained; PC receive UTC separate, no cross-sensor synchronization established.'}
                m.update(qualityTier='live-original')
                live.append((m,body))
                archived=dict(m);archive_body=body
                if self.archive_width is not None:
                    with Image.open(io.BytesIO(body)) as image:
                        image=image.convert('RGB');w=min(image.width,self.archive_width);h=max(1,round(image.height*w/image.width))
                        if (w,h)!=image.size:image=image.resize((w,h),Image.Resampling.LANCZOS)
                        out=io.BytesIO();image.save(out,'JPEG',quality=self.archive_quality,optimize=True);archive_body=out.getvalue()
                    archived.update(width=w,height=h,sha256=hashbytes(archive_body),originalFrameSha256=m['sha256'],qualityTier='archive-derivative',archiveDerivation={'method':'JPEG Lanczos resize/re-encode','quality':self.archive_quality,'sourceWidth':m['width'],'sourceHeight':m['height'],'targetWidth':w,'targetHeight':h,'originalSha256':m['sha256'],'cadenceHz':2,'lossy':True})
                if pid in retries:
                    # A prior receiver can have committed an original-quality row before its ACK.
                    # Preserve that old exact observation rather than create a second derivative.
                    prior=[x for _,x in archive.metadata(self.state,self.source,t-.000003,t+.000003,'video-frame') if x.get('packetIdentity')==pid]
                    if prior:
                        if len(prior)!=1 or (prior[0].get('originalFrameSha256') or prior[0].get('sha256'))!=m['sha256']:raise ValueError('Conflicting prior camera archive receipt')
                        recovered=True;latest=(m,len(body),prior[0],len(archive_body));continue
                pending.append((t,archived,archive_body));latest=(m,len(body),archived,len(archive_body))
            if pending:
                if self.cap is None or time.time()-self.capacity_at>5:self.cap=ingress_spool.capacity(*self.hot);self.capacity_at=time.time()
                if self.cap['blocked']:raise ValueError('Durable camera ingress capacity blocked')
                self.writer.begin()
                try:
                    stored=archive.store(self.hot[0],pending,shard=True,writer=self.writer);self.writer.finish(True)
                    if stored!=len(pending):
                        for t,m,b in pending:
                            if not any(x.get('packetIdentity')==m['packetIdentity'] and x.get('sha256')==m['sha256'] for _,x in archive.metadata(self.state,self.source,t-.000002,t+.000002,'video-frame')):raise ValueError('Exact archive commit not confirmed')
                    self.journal.acknowledge(rows,{}, {})
                except Exception:
                    if self.writer.batch:self.writer.finish(False)
                    raise
            if recovered and not pending:self.journal.acknowledge(rows,{}, {})
            if pending or recovered:
                for m,body in live:live_ring.put(self.source,m,body)
                if latest:self.status(*latest)
            return [{'packetId':x[0],'packetSha256':x[1]} for x in rows]
    def migrate(self):
        while True:
            try:ingress_spool.migrate_one(self.state,self.source);archive.expire(archive.source_shard(self.cold,self.source)/'cold-ingress',time.time())
            except (OSError,ValueError,archive.sqlite3.Error):pass
            time.sleep(60)
    def close(self):self.writer.close();self.journal.d.close();live_ring.close(self.source)
def preview_server(engine,port):
    if not integer(port,1024,65535):raise ValueError('Invalid local preview port')
    root='/v1/camera/'+engine.source
    class Preview(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if self.client_address[0]!='127.0.0.1' or self.headers.get('Host')!=f'127.0.0.1:{port}' or self.path not in (root+'/latest',root+'/status'):
                self.send_error(404);return
            if self.path.endswith('/status'):
                try:body=(engine.state/'local-camera-sensors'/(engine.source+'.json')).read_bytes()
                except OSError:self.send_error(404);return
                self.send_response(200);self.send_header('Content-Type','application/json')
            else:
                row=live_ring.latest(engine.source)
                if not row:self.send_error(503,'Fresh camera frame unavailable');return
                _,m,body=row;c=m['captureClock'];self.send_response(200);self.send_header('Content-Type','image/jpeg')
                for key,value in {'X-Housebot-Source':engine.source,'X-Housebot-Observed-At':m['observedAt'],'X-Housebot-Frame-Sha256':m['sha256'],'X-Housebot-Frame-Version':f"{c['streamEpoch']}:{c['sequence']}:{m['sha256']}",'X-Housebot-Width':m['width'],'X-Housebot-Height':m['height'],'X-Housebot-World-Geometry-Eligible':'false'}.items():self.send_header(key,str(value))
            self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','private, no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
            try:self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError):pass
    return http.server.ThreadingHTTPServer(('127.0.0.1',port),Preview)
def serve(config,state):
    cfg=json.loads(Path(config).read_text(encoding='utf-8-sig'));engine=CameraIngest(state,cfg['source'],cfg['deviceUid'],display_name=cfg.get('displayName'),archive_width=cfg.get('archiveWidth'),archive_quality=cfg.get('archiveQuality',75),preview_port=cfg.get('previewPort'))
    pem=Path(cfg['clientCertificate']).read_text(encoding='ascii');pin=hashbytes(ssl.PEM_cert_to_DER_cert(pem))
    threading.Thread(target=engine.migrate,daemon=True).start()
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def setup(self):super().setup();self.connection.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        def log_message(self,*args):pass
        def do_POST(self):
            try:
                if self.path!='/v1/camera':raise ValueError('Unknown route')
                cert=self.connection.getpeercert(binary_form=True)
                if not cert or hashbytes(cert)!=pin:raise ValueError('Unenrolled peer')
                n=int(self.headers.get('Content-Length',0))
                if not 0<n<=LIMIT:raise ValueError('Invalid request size')
                request=json.loads(self.rfile.read(n));packets=request.get('immutablePackets')
                if not isinstance(packets,list):raise ValueError('Immutable camera batch required')
                body=json.dumps({'acknowledgedPackets':engine.batch(packets)}).encode();code=200
            except (ValueError,KeyError,TypeError,OSError,archive.sqlite3.Error) as e:
                body=json.dumps({'accepted':False,'error':str(e)[:100]}).encode();code=400
            self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers()
            try:self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError):pass
    server=http.server.ThreadingHTTPServer((cfg['bind'],cfg['port']),Handler)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cfg['serverCertificate'],cfg['serverKey']);ctx.load_verify_locations(cafile=cfg['clientCertificate']);ctx.verify_mode=ssl.CERT_REQUIRED
    server.socket=ctx.wrap_socket(server.socket,server_side=True)
    if engine.preview_port:
        preview=preview_server(engine,engine.preview_port);threading.Thread(target=preview.serve_forever,daemon=True).start()
    server.serve_forever()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',required=True);p.add_argument('--state',required=True);a=p.parse_args();serve(a.config,a.state)


