"""Temporary, producer-independent foreground content for Kiosk Unified."""
import base64, hashlib, json, os, tempfile, time, urllib.parse, urllib.request
from pathlib import Path
from slide_client import SlideClient

DEFAULT_MS=900000
MIMES={'image/png','image/jpeg','image/webp','image/gif','image/svg+xml','text/html','video/mp4','video/webm'}
def validate(r):
    if not isinstance(r,dict) or not isinstance(r.get('id'),str) or not r['id']:raise ValueError('Invalid request ID')
    kind=r.get('kind')
    if kind=='clear':return r.copy()
    if kind not in ('image','html','url','video','browser'):raise ValueError('Unknown content kind')
    duration=r.get('durationMs',DEFAULT_MS)
    if duration is not None and (type(duration)!=int or duration<=0):raise ValueError('Invalid duration')
    if kind=='browser':
        if r.get('action') not in ('back','forward','reload'):raise ValueError('Unknown browser action')
    elif kind=='url':
        parsed=urllib.parse.urlsplit(r.get('url',''))
        if parsed.scheme not in ('https','http') or not parsed.hostname or parsed.username or parsed.password:raise ValueError('Invalid web address')
    else:
        if r.get('mime') not in MIMES:raise ValueError('Unknown media type')
        content=base64.b64decode(r['data'],validate=True)
        if not content or hashlib.sha256(content).hexdigest()!=r.get('sha256'):raise ValueError('Content digest mismatch')
    return {**r,'durationMs':duration}
class Foreground:
    def __init__(self,path,now):
        self.path=Path(path);self.now=now
        try:self.state=json.loads(self.path.read_text())
        except FileNotFoundError:self.state={'request':None,'phase':'idle','startedAt':None}
    def save(self):
        with tempfile.NamedTemporaryFile(mode='w',dir=self.path.parent,prefix='.foreground-',delete=False) as f:
            json.dump(self.state,f,separators=(',',':'));f.flush();os.fsync(f.fileno());tmp=f.name
        os.replace(tmp,self.path)
    def accept(self,r):
        if not r:return False
        if self.state['request'] and self.state['request']['id']==r.get('id'):return False
        r=validate(r)
        self.state={'request':r,'phase':'cleared' if r['kind']=='clear' else 'pending','startedAt':None}
        self.save();return True
    def selected(self):
        r=self.state['request']
        if not r or self.state['phase'] not in ('pending','displayed','loaded'):return None
        n=self.now();start=self.state['startedAt'];d=r.get('durationMs')
        if start is not None and d is not None and n>=start+d:
            self.state['phase']='expired';self.save();return None
        return {'token':r['id'],'item':{'kind':'foreground','id':r['id']},'shown':start is not None,'visibleMs':0 if start is None else n-start}
    def heartbeat(self,visible,token,ready,failed):
        c=self.selected()
        if c is None or c['token']!=token or not visible:return
        if failed:
            self.state['phase']='failed';self.save()
        elif ready and self.state['startedAt'] is None:
            self.state['startedAt']=self.now()
            self.state['phase']='loaded' if self.state['request']['kind']=='url' else 'displayed'
            self.save()
    def receipt(self):
        r=self.state['request']
        return {'id':None if not r else r['id'],'phase':self.state['phase'],'startedAt':self.state['startedAt'],**({'browser':self.state['browser']} if self.state.get('browser') else {})}
    def metadata(self,token):
        c=self.selected()
        if not c or c['token']!=token:return None
        return {k:v for k,v in self.state['request'].items() if k!='data'}
    def data(self,token):
        m=self.metadata(token)
        if not m or m['kind'] in ('url','browser'):return None
        return base64.b64decode(self.state['request']['data']),m['mime']
class DisplayClient:
    """Poll through the already enrolled archive's pinned mTLS connection."""
    def __init__(self,slide):
        self.slide=slide;self.base=slide.base.rsplit('/',1)[0]+'/kiosk_display'
    def poll(self,receipt):
        body=json.dumps(receipt).encode();req=urllib.request.Request(self.base+'/pull',data=body,headers={'Content-Type':'application/json'},method='POST')
        with self.slide.connection().open(req,timeout=5) as r:return json.load(r).get('request')
