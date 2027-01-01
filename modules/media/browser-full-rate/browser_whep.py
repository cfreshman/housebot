"""Paired WHEP read signaling for an already registered actual display surface.
The display resolver is trusted local authority, not caller-selected paths/URLs.
No screenshot, tab capture, device permission, or source creation occurs here.
"""
import hashlib,re,time,threading,urllib.parse
from browser_whip import http,EPOCH,PATH,ID

def check_read_offer(sdp):
    if not isinstance(sdp,str) or not 10<=len(sdp.encode())<=14000 or '\x00' in sdp:raise ValueError('Invalid receive offer')
    lines=sdp.replace('\r\n','\n').split('\n');media=[x for x in lines if x.startswith('m=')]
    if len(media)!=1 or not media[0].startswith('m=video ') or 'UDP/TLS/RTP/SAVPF' not in media[0] or 'a=recvonly' not in lines:raise ValueError('Only one receive-only video track is supported')
    if not any(x.startswith('a=fingerprint:sha-256 ') for x in lines) or not any(x.startswith('a=ice-ufrag:') for x in lines):raise ValueError('DTLS/ICE offer required')
    return sdp.encode()
def location(base,path,value):
    if not isinstance(value,str):raise ValueError('WHEP session Location missing')
    u=urllib.parse.urlsplit(urllib.parse.urljoin(base+'/'+path+'/whep',value));b=urllib.parse.urlsplit(base)
    if (u.scheme,u.netloc)!=(b.scheme,b.netloc) or u.query or u.fragment or u.username or not re.fullmatch('/'+re.escape(path)+r'/whep/[A-Za-z0-9_-]{1,128}',u.path):raise ValueError('Unexpected WHEP session Location')
    return u.path
class Receiver:
    def __init__(self,*,resolve,whip_port,on_receipt=lambda *_:None,now=time.monotonic):
        self.resolve=resolve;self.on_receipt=on_receipt;self.base=f'http://127.0.0.1:{whip_port}';self.now=now;self.sessions={};self.lock=threading.RLock()
    def execute(self,viewer,m,body=b''):
        if body:raise ValueError('Read signaling metadata only')
        src=m.get('sourceId');display=m.get('displayId');epoch=m.get('epoch');op=m.get('type')
        if src!='kiosk-surface' or not isinstance(display,str) or not ID.fullmatch(display):raise ValueError('Registered display identity required')
        if op=='read-video-capabilities':
            record=self.resolve(viewer,src,display)
            return {'ok':True,'type':'read-video-capabilities','sourceId':src,'displayId':display,'available':bool(record),'surfaceAvailable':bool(record),'webRtcVideo':bool(record)}
        if not isinstance(epoch,str) or not EPOCH.fullmatch(epoch):raise ValueError('Invalid read epoch')
        key=(hashlib.sha256(viewer.encode()).hexdigest(),src,display,epoch)
        with self.lock:
            prior=self.sessions.get(key)
            if op=='read-video-stop':
                if not prior:return {'ok':False,'type':'read-video-stopped','sourceId':src,'displayId':display,'epoch':epoch,'error':'No matching read session'}
                self._close(key)
                return {'ok':True,'type':'read-video-stopped','sourceId':src,'displayId':display,'epoch':epoch}
            record=self.resolve(viewer,src,display)
            if not isinstance(record,dict) or record.get('sourceId')!=src or record.get('kind')!='display-surface' or record.get('ready') is not True or not PATH.fullmatch(record.get('path','')):
                if prior:self._close(key)
                raise ValueError('Display read target not authorized or live')
            path=record['path'];surface=record.get('session')
            if op=='read-video-offer':
                if prior:raise ValueError('Read session already open')
                offer=check_read_offer(m.get('sdp'));answer,headers=http('POST',self.base,'/'+path+'/whep',offer,'application/sdp',(201,));loc=location(self.base,path,headers.get('Location'))
                try:
                    if headers.get_content_type()!='application/sdp':raise ValueError('WHEP answer not SDP')
                    self.sessions[key]=(path,loc,self.now(),surface,0)
                    return {'ok':True,'type':'read-video-answer','sourceId':src,'displayId':display,'epoch':epoch,'surfaceSession':surface,'sdp':answer.decode('utf8')}
                except BaseException:
                    try:http('DELETE',self.base,loc,expected=(200,204))
                    except OSError:pass
                    raise
            if not prior or prior[0]!=path or prior[3]!=surface:
                if prior:self._close(key)
                return {'ok':False,'type':op,'sourceId':src,'displayId':display,'epoch':epoch,'error':'No matching active display session'}
            if op=='read-video-status':
                self.sessions[key]=(prior[0],prior[1],self.now(),prior[3],prior[4])
                return {'ok':True,'type':'read-video-status','sourceId':src,'displayId':display,'epoch':epoch,'surfaceSession':surface,'signalingSessionBound':True,'surfaceAvailable':True,'note':'Browser inbound decoded-frame receipt is required to establish actual playback.'}
            if op=='surface-render-receipt':
                frames=m.get('framesDecoded');width=m.get('width');height=m.get('height');presented=m.get('framesPresented');codec=m.get('codec')
                if m.get('surfaceSession')!=surface or type(frames) is not int or not 1<=frames<=2**53-1 or frames<prior[4] or any(type(x) is not int or not 1<=x<=8192 for x in (width,height)):raise ValueError('Invalid browser render receipt')
                if presented is not None and (type(presented) is not int or not 0<=presented<=2**53-1):raise ValueError('Invalid presented-frame receipt')
                if codec is not None and (not isinstance(codec,str) or len(codec)>64):raise ValueError('Invalid browser codec receipt')
                self.sessions[key]=(prior[0],prior[1],self.now(),prior[3],frames)
                receipt={'sourceId':src,'displayId':display,'epoch':epoch,'surfaceSession':surface,'framesDecoded':frames,'framesPresented':presented,'codec':codec,'width':width,'height':height,'receivedAtMs':time.time_ns()/1e6,'basis':'Authenticated browser inbound frame stats; not an independent visual observation'}
                self.on_receipt(viewer,display,receipt)
                return {'ok':True,'type':'surface-render-ack','sourceId':src,'displayId':display,'epoch':epoch,'framesDecoded':frames}
            raise ValueError('Unsupported display read operation')
    def _close(self,key):
        _,loc,_,_,_=self.sessions.pop(key)
        try:http('DELETE',self.base,loc,expected=(200,204))
        except OSError:pass
    def expire(self,seconds=20):
        with self.lock:
            for k,s in list(self.sessions.items()):
                if self.now()-s[2]>seconds:self._close(k)
    def close(self):
        with self.lock:
            for k in list(self.sessions):self._close(k)
