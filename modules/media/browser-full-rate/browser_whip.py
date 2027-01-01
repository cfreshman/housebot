"""Owner-bound browser WHIP signaling; no public/local HTTP endpoint added here.
Called only from authenticated browser sensor RPC. The media service has an
independent loopback HTTP/API/RTSP origin and explicitly configured ICE listener.
"""
import hashlib,json,re,threading,time,urllib.error,urllib.parse,urllib.request,uuid,math
from dataclasses import dataclass
ID=re.compile(r'^browser-[0-9a-f]{24}$'); EPOCH=re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
PATH=re.compile(r'^browser-session-[0-9a-f]{32}$')
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
OPENER=urllib.request.build_opener(NoRedirect,urllib.request.ProxyHandler({}))

def check_offer(sdp):
    if not isinstance(sdp,str) or not 10<=len(sdp.encode())<=14000 or '\x00' in sdp:raise ValueError('Invalid offer size')
    lines=sdp.replace('\r\n','\n').split('\n'); media=[x for x in lines if x.startswith('m=')]
    if len(media)!=1 or not media[0].startswith('m=video ') or 'UDP/TLS/RTP/SAVPF' not in media[0] or 'a=sendonly' not in lines:raise ValueError('Only one consented send-only video track is supported')
    if not any(x.startswith('a=fingerprint:sha-256 ') for x in lines) or not any(x.startswith('a=ice-ufrag:') for x in lines):raise ValueError('DTLS/ICE offer required')
    return sdp.encode()

def http(method,base,path,body=None,content=None,expected=(200,)):
    if not re.fullmatch(r'http://127\.0\.0\.1:[0-9]{4,5}',base) or not path.startswith('/') or path.startswith('//'):raise ValueError('Local fixed media origin required')
    req=urllib.request.Request(base+path,data=body,method=method,headers={} if content is None else {'Content-Type':content})
    with OPENER.open(req,timeout=8) as res:
        if res.status not in expected:raise ValueError('Media service status mismatch')
        raw=res.read(65537)
        if len(raw)>65536:raise ValueError('Media response too large')
        return raw,res.headers

def session_location(base,path,value):
    if not isinstance(value,str):raise ValueError('WHIP session Location missing')
    u=urllib.parse.urlsplit(urllib.parse.urljoin(base+'/'+path+'/whip',value));b=urllib.parse.urlsplit(base)
    if (u.scheme,u.netloc)!=(b.scheme,b.netloc) or u.query or u.fragment or u.username or not re.fullmatch('/'+re.escape(path)+r'/whip/[A-Za-z0-9_-]{1,128}',u.path):raise ValueError('Unexpected WHIP session Location')
    return u.path
def sender_stats(value):
    if not isinstance(value,dict) or value.get('basis')!='browser-sender-getStats':return None
    fields={'track':('width','height','frameRate'),'source':('width','height','frames','framesPerSecond','timestamp'),'requested':('maxBitrate','maxFramerate'),'outbound':('frameWidth','frameHeight','framesEncoded','framesSent','framesPerSecond','bytesSent','packetsSent','totalEncodeTime','timestamp','availableOutgoingBitrate','currentRoundTripTime','targetBitrate','framesDropped','framesDiscardedOnSend','qualityLimitationResolutionChanges','keyFramesEncoded','retransmittedPacketsSent'),'network':('packetsLost','fractionLost','roundTripTime','jitter')}
    result={'basis':'browser-sender-getStats','receivedAtMs':time.time_ns()/1e6}
    age=value.get('collectionAgeMs')
    if type(age) in (int,float) and math.isfinite(age) and 0<=age<=5000:result['collectionAgeMs']=age
    for section,keys in fields.items():
        v=value.get(section)
        if not isinstance(v,dict):continue
        result[section]={k:v[k] for k in keys if type(v.get(k)) in (int,float) and math.isfinite(v[k]) and v[k]>=0}
        if section=='outbound' and v.get('qualityLimitationReason') in ('none','cpu','bandwidth','other'):result[section]['qualityLimitationReason']=v['qualityLimitationReason']
    return result
@dataclass
class Session:
    owner:str;source:str;epoch:str;path:str;location:str;decoder:object;opened:float;last_status:float;last_native_progress:float=0;last_native_frames:int=0;sender_stats:dict|None=None
class Controller:
    def __init__(self,*,authorize,decoder,whip_port,api_port,rtsp_port,enabled=False,now=time.monotonic):
        self.authorize=authorize;self.decoder=decoder;self.whip=f'http://127.0.0.1:{whip_port}';self.api=f'http://127.0.0.1:{api_port}';self.rtsp=f'rtsp://127.0.0.1:{rtsp_port}';self.enabled=enabled;self.now=now;self.sessions={};self.lock=threading.RLock()
    def ready(self):
        if not self.enabled:return False
        try:http('GET',self.api,'/v3/config/global/get');return True
        except (OSError,ValueError):return False
    def execute(self,viewer,m,body=b''):
        if body:raise ValueError('Video signaling metadata only')
        op=m.get('type');src=m.get('sourceId');epoch=m.get('epoch')
        with self.lock:
            if op=='video-capabilities':return {'ok':True,'type':'video-capabilities','webRtcVideo':self.ready(),'audioTransport':'paired-browser-native-pcm','timeBasis':'Receiver PTS and receipt; exposure unverified'}
            if not isinstance(src,str) or not ID.fullmatch(src) or not isinstance(epoch,str) or not EPOCH.fullmatch(epoch) or not self.authorize(viewer,src):raise ValueError('Unknown or unauthorized camera source')
            owner=hashlib.sha256(viewer.encode()).hexdigest();key=(owner,src,epoch);existing=self.sessions.get(key)
            if op=='video-offer':
                if not self.ready():raise ValueError('Full-rate media service unavailable')
                if existing:return {'ok':False,'error':'Session already exists; stop before renegotiation'}
                if any(s.source==src for s in self.sessions.values()):raise ValueError('Source already has a live session')
                offer=check_offer(m.get('sdp'));path='browser-session-'+uuid.uuid4().hex;location=None;created=False;worker=None
                try:
                    http('POST',self.api,'/v3/config/paths/add/'+path,b'{"source":"publisher"}','application/json',(200,201,204));created=True
                    answer,headers=http('POST',self.whip,'/'+path+'/whip',offer,'application/sdp',(201,));location=session_location(self.whip,path,headers.get('Location'))
                    if headers.get_content_type()!='application/sdp':raise ValueError('WHIP answer not SDP')
                    worker=self.decoder(src,epoch,path,self.rtsp+'/'+path)
                    self.sessions[key]=Session(owner,src,epoch,path,location,worker,self.now(),self.now())
                    return {'ok':True,'type':'video-answer','sourceId':src,'epoch':epoch,'sdp':answer.decode('utf8')}
                except BaseException:
                    if worker:worker.close()
                    if location:
                        try:http('DELETE',self.whip,location,expected=(200,204))
                        except OSError:pass
                    if created:
                        try:http('DELETE',self.api,'/v3/config/paths/delete/'+path,expected=(200,204))
                        except OSError:pass
                    raise
            if op=='video-status':
                if not existing:return {'ok':False,'type':'video-status','error':'No session','sourceId':src,'epoch':epoch}
                existing.last_status=self.now();stats=sender_stats(m.get('senderStats'));
                if stats is not None:existing.sender_stats=stats
                return {'ok':True,'type':'video-status','sourceId':src,'epoch':epoch,'inboundVideo':existing.decoder.receipt()}
            if op=='video-stop':
                if existing:self._close(key)
                return {'ok':True,'type':'video-stopped','sourceId':src,'epoch':epoch}
            raise ValueError('Unsupported video operation')
    def _close(self,key):
        s=self.sessions.pop(key);s.decoder.close()
        try:http('DELETE',self.whip,s.location,expected=(200,204))
        except OSError:pass
        try:http('DELETE',self.api,'/v3/config/paths/delete/'+s.path,expected=(200,204))
        except OSError:pass
    def expire(self,seconds=20,max_control_gap=90,media_grace=5):
        """Control congestion is not a broken camera. Real decoder progress may
        keep the already authorized session alive briefly; explicit stop remains
        immediate, and a dead/cancelled peer cannot keep its lease alive."""
        now=self.now()
        with self.lock:
            for k,s in list(self.sessions.items()):
                receipt=s.decoder.receipt();frames=receipt.get('packetsReceived',0) if receipt.get('continuousDecodeCalls')==0 else receipt.get('framesDecoded',0)
                if receipt.get('ready') is True and type(frames) is int and frames>s.last_native_frames:
                    s.last_native_frames=frames;s.last_native_progress=now
                age=now-s.last_status
                if age<=seconds:continue
                active=receipt.get('ready') is True and s.last_native_frames>0 and now-s.last_native_progress<=media_grace
                if not active or age>max_control_gap:self._close(k)
    def close(self):
        with self.lock:
            for k in list(self.sessions):self._close(k)


