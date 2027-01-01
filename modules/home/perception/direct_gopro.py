import base64, ipaddress, json, ssl, urllib.request, urllib.parse
from pathlib import Path
class DirectGoPro:
    def __init__(self, config):
        self.config=Path(config);cfg=json.loads(self.config.read_text())
        self.ip=str(ipaddress.ip_address(cfg['ip']))
        if not ipaddress.ip_address(self.ip).is_private:raise ValueError('camera LAN must be private')
        ctx=ssl.create_default_context(cafile=str(self.config.with_name(self.config.stem+'-ca.pem')))
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx))
        self.auth='Basic '+base64.b64encode((cfg['username']+':'+cfg['password']).encode()).decode()
    def get(self,path,params=None):
        url='https://'+self.ip+path+('?' + urllib.parse.urlencode(params) if params else '')
        with self.opener.open(urllib.request.Request(url,headers={'Authorization':self.auth}),timeout=6) as r:
            return json.load(r)
    def start(self,port):
        ans=self.get('/gopro/webcam/start',{'res':12,'fov':3,'port':port,'protocol':'TS'})
        if ans.get('error',0)!=0:raise RuntimeError('webcam start rejected')
    def stop(self):
        try:self.get('/gopro/webcam/stop')
        except Exception:pass
