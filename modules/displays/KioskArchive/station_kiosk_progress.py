"""Display-only Kiosk 3D projection: current measured phase and actual preview images."""
import base64,json,os,pathlib,re,subprocess,tempfile,time
from datetime import datetime
RUN_ID=re.compile(r"^run-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$")
ACTIVE={'neutrino','shape-sample','shape-decode','orthographic','ming-viewset','viewset-review','background-mask','hunyuan2mv','hunyuan-2mv','ming-primary','ming-opposite','turntable','holding-current-display'}
def millis(text):
    try:return round(datetime.fromisoformat(text.replace('Z','+00:00')).timestamp()*1000)
    except (TypeError,ValueError,AttributeError):return None
class Progress:
    def __init__(self,base):
        self.base=pathlib.Path(base)
        self.previews={}
    def preview(self,path):
        try:
            info=path.stat()
            key=(str(path),info.st_mtime_ns,info.st_size)
            if key in self.previews:return self.previews[key]
            with tempfile.TemporaryDirectory(prefix='kiosk-progress-') as tmp:
                target=pathlib.Path(tmp)/'preview.jpg'
                subprocess.run(['/usr/bin/sips','-s','format','jpeg','-s','formatOptions','60','-Z','384',str(path),'--out',str(target)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=5)
                data=target.read_bytes()
            if len(data)>200000:return None
            result=base64.b64encode(data).decode('ascii')
            self.previews={k:v for k,v in self.previews.items() if k[0]!=str(path)}
            self.previews[key]=result;return result
        except (OSError,subprocess.SubprocessError):return None
    def snapshot(self):
        status=json.loads((self.base/'generation-status.json').read_text())
        phase=status.get('phase','unknown');ident=status.get('id')
        result={'phase':phase,'phaseAt':millis(status.get('at')),'observedAt':round(time.time()*1000),'active':phase in ACTIVE}
        if not isinstance(ident,str) or not RUN_ID.fullmatch(ident):
            result['active']=False
            self.previews.clear();return result
        run=self.base/ident
        try:
            birth=run.stat().st_birthtime
            result['startedAt']=round(birth*1000)
        except (OSError,AttributeError):pass
        result['id']=ident
        if not result['active']:
            self.previews.clear();return result
        try:
            name=(run/'name.txt').read_text(encoding='utf-8').strip()
            if name:result['name']=name[:160]
        except OSError:pass
        if phase=='neutrino' and status.get('turn') in (1,2):result['turn']=status['turn']
        elif phase=='shape-sample':
            try:
                p=json.loads((run/'viewset/output/progress.json').read_text())
                n,total=p.get('model_evals'),p.get('expected_evals')
                if type(n) is int and type(total) is int and 0<=n<=total and total>0:result['measured']={'current':n,'total':total,'unit':'evaluations'}
            except (OSError,ValueError):pass
        elif phase in ('ming-viewset','ming-primary','ming-opposite'):
            try:
                log=run/('opposite-ming.log' if phase=='ming-opposite' else 'ming.log')
                # Only measured stage counters, not raw logs or prompts.
                data=log.read_text(errors='replace')
                steps=re.findall(r'^\[ming-image\] step (\d+)/(\d+) \(',data,re.M)
                if steps:
                    n,total=map(int,steps[-1])
                    if 0<=n<=total and total>0:result['measured']={'current':n,'total':total,'unit':'steps'}
            except OSError:pass
        # Compact JPEGs from actual producer artifacts. Never expose paths or
        # source prompt/metadata; no generated stand-ins and no archive writes.
        paths={'shape':run/'viewset/guide.png','paint':run/'viewset/sheet.png','render':run/'reconstruction/preview.png'}
        self.previews={k:v for k,v in self.previews.items() if k[0].startswith(str(run)+'/')}
        images={}
        for key,path in paths.items():
            if path.is_file():
                value=self.preview(path)
                if value:images[key]=value
        if images:result['previews']=images
        return result
    def send(self,pc,tls):
        body=json.dumps(self.snapshot(),separators=(',',':')).encode()
        args=['/usr/bin/curl','--noproxy','*','--connect-timeout','4','--max-time','8','--fail','--silent','--show-error','--cacert',str(tls/'server.crt'),'--cert',str(tls/'client.crt'),'--key',str(tls/'client.key'),'-H','Content-Type: application/json','--data-binary','@-',pc+'/kiosk3d_archive/progress']
        response=subprocess.run(args,input=body,capture_output=True,check=True)
        if json.loads(response.stdout).get('ok') is not True:raise ValueError('No progress receipt')
if __name__=='__main__':
    import sys
    print(json.dumps(Progress(sys.argv[1]).snapshot(),separators=(',',':')))
