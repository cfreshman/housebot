"""Authenticated remote microphone ingest; no listener starts on import."""
import argparse,base64,hashlib,http.server,json,math,os,re,ssl,time,socket
from pathlib import Path
from threading import RLock
from copy import deepcopy
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import sensor_archive
import ingress_spool
from threading import Thread
RATE=16000
HOP=7680
WINDOW=15600
NANO=1_000_000_000
LIMIT=1048576
SAFE=re.compile(r'[a-z][a-z0-9-]{0,63}$')
def utc(t):
    import datetime
    return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat()
class Ingest:
    def __init__(self,state,peers):
        self.state=Path(state);self.peers=peers;self.tracks={};self.native_stats={};self.last_prune={};self.lock=RLock();self.writer=sensor_archive.PartitionWriter();self.pending_markers=None;self.capacity_snapshot=None;self.capacity_checked=0
    def marker(self,target,data):
        if self.pending_markers is not None:
            self.pending_markers[target]=data;return
        try:
            tmp=target.with_suffix('.tmp');tmp.write_text(json.dumps(data),encoding='utf8');os.replace(tmp,target)
        except OSError:pass # PCM commit remains authoritative; a busy status reader cannot drop audio
    def batch(self,peer,packets):
        # Batch-level atomicity on one source/hour. An hour-boundary can span
        # partitions; each commit remains a distinct immutable archive receipt.
        with self.lock:
            previous=(deepcopy(self.tracks),deepcopy(self.native_stats))
            self.writer.begin();self.pending_markers={};accepted=0
            try:
                for packet in packets:
                    try:self.packet(peer,packet);accepted+=1
                    except (ValueError,KeyError,TypeError):pass
                self.writer.finish(True)
            except Exception as e:
                if self.writer.batch:self.writer.finish(False)
                self.tracks,self.native_stats=previous
                self.pending_markers=None
                raise e
            markers=self.pending_markers;self.pending_markers=None
            for target,data in markers.items():self.marker(target,data)
            return accepted
    def packet(self,peer,packet,now=None):
        now=time.time() if now is None else now
        source=self.peers.get(peer)
        if not source or not SAFE.fullmatch(source) or packet.get('source')!=source:raise ValueError('peer/source mismatch')
        epoch=packet.get('epoch'); seq=packet.get('sequence'); sample=packet.get('sampleStart'); end=packet.get('endUtcNs')
        if not isinstance(epoch,str) or len(epoch)>80 or not epoch or type(seq)is not int or type(sample)is not int or type(end)is not int or min(seq,sample)<0:raise ValueError('invalid capture metadata')
        if packet.get('kind')=='native':
            return self.native(source,packet,now)
        if packet.get('sampleRate')!=RATE or packet.get('channels')!=1 or packet.get('sampleFormat')!='s16le':raise ValueError('invalid PCM format')
        raw=base64.b64decode(packet['pcm'],validate=True)
        if len(raw)!=2*HOP:raise ValueError('invalid PCM packet')
        if sensor_archive.policy(self.state) is None:raise ValueError('archive capture is not enabled')
        with self.lock:
            prev=self.tracks.get(source)
            if prev and prev['epoch']==epoch and seq<=prev['seq']:raise ValueError('duplicate or out-of-order packet')
            # Only join contiguous nominal sample indices and near-contiguous capture times.
            continuous=prev and prev['epoch']==epoch and seq==prev['seq']+1 and sample==prev['sample']+HOP
            # Archive uses an independently labelled receiver-UTC nominal sample anchor.
            # Preserve device clock metadata; never equate its UTC estimate with Box time.
            # Use actual receiver UTC for indexing; stream continuity is a property of sample counters,
            # not a wall-clock fit. The exact PCM stitch computes its own nominal anchor/residual.
            target=now
            generation=prev['generation'] if continuous else f'{epoch}:{seq}'
            rolling=((prev['rolling'] if continuous else b'')+raw)[-2*WINDOW:]
            self.tracks[source]={'epoch':epoch,'seq':seq,'sample':sample,'end':end,'archiveEnd':target,'rolling':rolling,'generation':generation}
            stored=0
            if len(rolling)==2*WINDOW:
                t=target
                m={'source':source,'mediaType':'audio-window','observedAt':utc(t),'startAt':utc(t-WINDOW/RATE),'endAt':utc(t),
                   'sampleRate':RATE,'channels':1,'sampleFormat':'s16le','sampleCount':WINDOW,'sha256':hashlib.sha256(rolling).hexdigest(),
                   'timeBasis':'Box receiver UTC indexing, exact source-relative 16 kHz sample counters. Clip reconstruction uses nominal sample-count time anchored from receipts and reports residual. Device host UTC estimate preserved separately; no synchronization claim.',
                   'captureClock':{'streamEpoch':epoch,'sequence':seq,'sampleEnd':sample+HOP,'hostEndUtcNs':end,'inputDeviceID':packet.get('inputDeviceID'),'emittedMonotonicNs':packet.get('emittedMonotonicNs'),'receivedUtcNs':round(now*NANO)},
                   'streamEpoch':generation}
                root=self.destination(source)
                stored=sensor_archive.store(root,[(t,m,rolling)],shard=True,writer=self.writer)
                self.prune(root,source,now)
            marker={'schema':1,'source':source,'observedAt':target,'lastSuccessAt':now,'rawAudioRetained':bool(stored),'audioRetentionSeconds':sensor_archive.WEEK,'storedWindow':bool(stored),'streamEpoch':generation,'clockSynchronization':'unverified'}
            target=self.state/f'remote-audio-{source}.json';self.marker(target,marker)
            return {'accepted':True,'storedWindow':bool(stored)}
    def destination(self,source):
        cold=sensor_archive.policy(self.state)
        if cold is None:raise ValueError('archive capture is disabled')
        spool=sensor_archive.spool_policy(self.state)
        if spool is None:
            try:configured=json.loads((self.state/'historical-sensor-policy.json').read_text(encoding='utf-8-sig')).get('remoteIngestRoot')
            except (OSError,ValueError):configured=None
            if configured:raise ValueError('configured ingress policy invalid')
            return cold
        now=time.time()
        if self.capacity_snapshot is None or now-self.capacity_checked>5:
            self.capacity_snapshot=ingress_spool.capacity(*spool);self.capacity_checked=now
            cap=self.capacity_snapshot
            # Capacity receipt is independent of batch commit, including when ingress is blocked.
            target=self.state/f'remote-ingest-{source}.json';tmp=target.with_suffix('.tmp')
            try:
                tmp.write_text(json.dumps({'schema':1,'source':source,'observedAt':now,**cap,
                    'status':'capacity-blocked' if cap['blocked'] else 'available','retentionSeconds':sensor_archive.WEEK}),encoding='utf8')
                os.replace(tmp,target)
            except OSError:pass
        cap=self.capacity_snapshot
        if cap['blocked']:raise OSError('remote microphone ingress capacity blocked; no unverified data eviction')
        return spool[0]
    def prune(self,root,source,now):
        if now-self.last_prune.get(source,0)>600:
            cold=sensor_archive.policy(self.state)
            if cold is not None:
                shard=sensor_archive.source_shard(cold,source)
                sensor_archive.expire(shard,now)
                sensor_archive.expire(shard/'cold-ingress',now)
            self.last_prune[source]=now
    def move_closed(self,source):
        while True:
            try:
                result=ingress_spool.migrate_one(self.state,source)
                cold=sensor_archive.policy(self.state)
                if cold is not None:
                    shard=sensor_archive.source_shard(cold,source)
                    sensor_archive.expire(shard,time.time())
                    sensor_archive.expire(shard/'cold-ingress',time.time())
                target=self.state/f'remote-ingress-migration-{source}.json'
                tmp=target.with_suffix('.tmp');tmp.write_text(json.dumps({'schema':1,'source':source,'observedAt':time.time(),**result}),encoding='utf8');os.replace(tmp,target)
            except (OSError,ValueError):pass
            time.sleep(60)
    def native(self,source,p,now):
        rate=p.get('sampleRate');channels=p.get('channels');frames=p.get('sampleCount')
        end=p['endUtcNs'];start=p.get('startUtcNs')
        if not isinstance(rate,(int,float)) or not 8000<=rate<=192000 or type(channels)is not int or not 1<=channels<=8 or type(frames)is not int or not 1<=frames<=16384 or type(start)is not int or start>=end :raise ValueError('invalid native capture')
        fmt=p.get('sampleFormat');layout=p.get('layout')
        width={'f32le':4,'f64le':8,'s16le':2,'s32le':4}.get(fmt)
        if width is None or layout not in ('planar','interleaved'):raise ValueError('unsupported native format')
        raw=base64.b64decode(p['pcm'],validate=True)
        if len(raw)!=width*frames*channels:raise ValueError('invalid native PCM size')
        root=self.destination(source)
        m={'source':source,'mediaType':'audio-native','observedAt':utc(now),'startAt':utc(now-frames/rate),'endAt':utc(now),
           'sampleRate':rate,'channels':channels,'sampleCount':frames,'sampleFormat':fmt,'layout':layout,'sha256':hashlib.sha256(raw).hexdigest(),
           'timeBasis':'Box receiver UTC indexing; original host monotonic/sample time and host UTC estimate preserved. No cross-device sync claim.',
           'captureClock':{'streamEpoch':p['epoch'],'sequence':p['sequence'],'hostTime':p.get('hostTime'),'hostTimeNs':p.get('hostTimeNs'),'sampleTime':p.get('sampleTime'),'inputDeviceID':p.get('inputDeviceID'),'emittedMonotonicNs':p.get('emittedMonotonicNs'),'hostStartUtcNs':start,'hostEndUtcNs':end,'receivedUtcNs':round(now*NANO)}}
        stats={}
        with self.lock:
            previous=self.native_stats.get(source)
            if previous and previous['epoch']==p['epoch'] and p['sequence']<=previous['sequence']:raise ValueError('duplicate native frame')
            stored=sensor_archive.store(root,[(now,m,raw)],stats=stats,shard=True,writer=self.writer)
            self.prune(root,source,now)
            if stored:
                old=previous or {'first':now-frames/rate,'rawBytes':0,'storedBytes':0,'frames':0}
                record={**old,'epoch':p['epoch'],'sequence':p['sequence'],'last':now,
                    'rawBytes':old['rawBytes']+stats['rawBytes'],'storedBytes':old['storedBytes']+stats['storedBytes'],'frames':old['frames']+1}
                self.native_stats[source]=record
                duration=max(.001,record['last']-record['first'])
                marker={'schema':1,'source':source,'nativeSampleRate':rate,'nativeChannels':channels,'nativeSampleFormat':fmt,'nativeLayout':layout,
                        'observedAt':now,'hostSampleTime':p.get('sampleTime'),'nativeFrames':record['frames'],'nativeRawBytes':record['rawBytes'],
                        'nativeStoredBytes':record['storedBytes'],'elapsedSeconds':duration,'nativeEstimatedBytesPerWeek':round(record['storedBytes']/duration*sensor_archive.WEEK),
                        'positionProvenance':'unknown; no acoustic ranging calibration','clockSynchronization':'unverified'}
                target=self.state/f'remote-native-{source}.json';self.marker(target,marker)
        return {'accepted':True,'storedNativeFrame':bool(stored)}

def serve(config,state):
    from ingest_journal import DurableIngest
    # Config contains only enrolled public certificate identities/paths; private keys stay on their owning hosts.
    cfg=json.loads(Path(config).read_text(encoding='utf-8-sig'));peers={}
    for item in cfg['clients']:
        pem=Path(item['certificate']).read_text(encoding='ascii')
        pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
        if pin in peers or item['source'] in peers.values():raise ValueError('duplicate peer/source identity')
        peers[pin]=item['source']
    engine=DurableIngest(state,peers)
    for source in peers.values():Thread(target=engine.move_closed,args=(source,),daemon=True).start()
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def setup(self):
            super().setup()
            self.connection.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        def log_message(self,*args):pass
        def do_POST(self):
            try:
                if self.path!='/v1/microphone':raise ValueError('unknown route')
                cert=self.connection.getpeercert(binary_form=True)
                if not cert:raise ValueError('missing client certificate')
                peer=hashlib.sha256(cert).hexdigest()
                n=int(self.headers.get('Content-Length',0))
                if not 0<n<=LIMIT:raise ValueError('invalid length')
                request=json.loads(self.rfile.read(n))
                if isinstance(request,dict) and 'immutablePackets' in request:
                    packets=request['immutablePackets']
                    if not isinstance(packets,list) or not 1<=len(packets)<=8:raise ValueError('invalid immutable batch')
                    ack=engine.immutable_batch(peer,packets)
                    body=json.dumps({'acknowledgedPackets':ack}).encode();self.send_response(200)
                    self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
                    return
                packets=request.get('packets') if isinstance(request,dict) and 'packets' in request else [request]
                if not isinstance(packets,list) or not 1<=len(packets)<=8:raise ValueError('invalid microphone batch')
                accepted=engine.batch(peer,packets)
                body=json.dumps({'acceptedPackets':accepted,'totalPackets':len(packets)}).encode();self.send_response(200)
            except (ValueError,KeyError,TypeError,OSError,sensor_archive.sqlite3.Error) as e:
                body=json.dumps({'accepted':False,'error':str(e)[:100]}).encode();self.send_response(400)
            self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    server=http.server.ThreadingHTTPServer((cfg['bind'],cfg['port']),Handler)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cfg['serverCertificate'],cfg['serverKey'])
    for item in cfg['clients']:ctx.load_verify_locations(cafile=item['certificate'])
    ctx.verify_mode=ssl.CERT_REQUIRED
    server.socket=ctx.wrap_socket(server.socket,server_side=True);server.serve_forever()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',required=True);p.add_argument('--state',required=True);a=p.parse_args();serve(a.config,a.state)



