"""Local Kiosk Unified display only. Existing generation, archives and Loading are independent."""
import argparse,datetime,hashlib,json,math,os,re,threading,time,urllib.request,urllib.parse,uuid
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from queue_state import QueueState
from foreground import Foreground,DisplayClient
from numeric_features import read_features,clean_packet,silence
from sim_client import SimClient,actual_sim
from slide_client import SlideClient,actual_slide
from wiki_qr import TitleCache
ROOT=Path(__file__).resolve().parent
WORK=ROOT.parent
# Both existing layouts use the same shared Station artwork presenter. The
# ordinary assembled path is preferred; legacy Kiosk runs beside the current
# experimental Station directory. This is a fixed read-only local module.
MEDIA_PRESENTER=WORK.parent/'Station'/'experimental'/'generic'/'station-generic-media.mjs'
if not MEDIA_PRESENTER.is_file():MEDIA_PRESENTER=WORK/'station-experimental'/'generic'/'station-generic-media.mjs'
THREED=Path('D:/turtle-hares/kiosk3d-archive');MUSIC=WORK.parent/'Kiosk'/'MusicVisualizer'
THREE=WORK/'dot-pinball-lab-20261226'/'main-current'/'node_modules'/'three';TLS=WORK/'dot-kiosk-archive'/'archive-tls';K2='http://127.0.0.1:18771'
ID=re.compile(r'run-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\Z')
SHA=re.compile(r'[a-f0-9]{64}\Z')
NOW=lambda:int(time.time()*1000)
def stamp(s):
    if not isinstance(s,str):return None
    try:return int(datetime.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()*1000)
    except (ValueError,OverflowError):return None
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def actual_3d(base,cutoff,seen):
    for folder in base.iterdir():
        if not ID.fullmatch(folder.name) or not folder.is_dir() or folder.is_symlink():continue
        key='3d:'+folder.name
        if key in seen:continue
        path=folder/'archive-manifest.json'
        try:
            m=json.loads(path.read_text());at=stamp(m.get('at'))
            if not at or at<=cutoff or m.get('id')!=folder.name:continue
            files={x['name']:x for x in m['files']}
            for name in ('sculpture.glb','caption.json'):
                f=files[name];p=folder/name
                if p.is_symlink() or not p.is_file() or p.stat().st_size!=f['bytes'] or digest(p)!=f['sha256']:raise ValueError('Incomplete archive')
            caption=json.loads((folder/'caption.json').read_text())
            yield {'key':key,'kind':'3d','id':folder.name,'sha256':files['sculpture.glb']['sha256'],'completedAt':at,'name':m.get('name') or caption.get('name') or '', 'caption':caption['caption']}
        except (OSError,ValueError,TypeError,KeyError):continue
def actual_2d(rows,cutoff,seen):
    if not isinstance(rows,list):return
    for row in rows:
        if not isinstance(row,dict):continue
        sha=row.get('sourceSha256');at=stamp(row.get('generatedAt'));seed=row.get('defaultSeed')
        if not isinstance(sha,str) or not SHA.fullmatch(sha) or not at or at<=cutoff or type(seed)!=int or not 0<=seed<=0xffffffff:continue
        key='2d:'+sha
        if key in seen:continue
        yield {'key':key,'kind':'2d','id':sha,'seed':seed,'completedAt':at,'name':str(row.get('title') or '')}
def local_k2_catalog():
    with urllib.request.urlopen(K2+'/api/catalog',timeout=5) as r:return json.load(r)
def features():
    try:
        with urllib.request.urlopen('http://127.0.0.1:18772/api/features',timeout=1) as r:return clean_packet(json.load(r)) or silence()
    except Exception:return silence()
class NowPlaying:
    """One cached projection from the existing Station feature-stream media event.
    No playback/provider calls, artwork, IDs or other media metadata exposed.
    """
    def __init__(self,clock=NOW):self.clock=clock;self.lock=threading.Lock();self.receipt=None
    def accept(self,sample):
        if not isinstance(sample,dict) or type(sample.get('at')) is not int:return
        with self.lock:
            if self.receipt is not None and sample['at']<=self.receipt['at']:return
            v=sample.get('value');v=v if isinstance(v,dict) else {};self.receipt={'at':sample['at'],'error':bool(sample.get('error')),'value':{'state':v.get('state'),'title':v.get('title'),'artist':v.get('artist'),'stationTitle':v.get('stationTitle'),'source':v.get('source'),'metadataState':v.get('metadataState'),'stationId':v.get('stationId'),'art':v.get('art')}}
    def current(self):
        with self.lock:r=self.receipt
        if not r or r.get('error') or not -1000<=self.clock()-r['at']<35000:return None
        v=r.get('value');title=v.get('title') if isinstance(v,dict) else None
        if not isinstance(title,str) or not title.strip() or v.get('state')!='playing':return None
        artist=v.get('artist') or v.get('stationTitle') or ''
        return {'title':title.strip(),'artist':artist.strip() if isinstance(artist,str) else '', 'cover':{k:v.get(k) for k in ('source','metadataState','stationId','art')}}
    def listen(self):
        while True:
            try:
                req=urllib.request.Request('http://127.0.0.1:18772/api/features',headers={'Accept':'text/event-stream'})
                with urllib.request.urlopen(req,timeout=5) as stream:
                    if not stream.headers.get('Content-Type','').startswith('text/event-stream'):raise ValueError('Expected existing feature stream')
                    event='';data=[]
                    while True:
                        line=stream.readline(65537)
                        if not line or len(line)>65536:break
                        line=line.decode('utf-8').rstrip('\r\n')
                        if not line:
                            if event=='media' and data:
                                try:self.accept(json.loads('\n'.join(data)))
                                except (ValueError,TypeError):pass
                            event='';data=[]
                        elif line.startswith('event:'):event=line[6:].lstrip()
                        elif event=='media' and line.startswith('data:'):data.append(line[5:].lstrip())
            except (OSError,ValueError,UnicodeError):pass
            time.sleep(2)

def record_actual_display(item):
    # An actual visible child's WebGL frame was acknowledged. Never mutate latest.json.
    old=THREED/'displayed.json';record={'id':item['id'],'modelSha256':item['sha256'],'displayedAt':NOW()}
    tmp=old.with_name('displayed-unified-'+uuid.uuid4().hex+'.tmp')
    tmp.write_text(json.dumps(record)+'\n');os.replace(tmp,old)
class App:
    def __init__(self,state,port,sim=None,slide=None):
        self.q=QueueState(state,NOW);self.lock=threading.RLock();self.port=port;self.now_playing=NowPlaying();self.sim=sim or SimClient(tls=TLS);self.slide=slide or SlideClient(tls=TLS);self.wiki=TitleCache(ROOT/'wiki-qr-cache');self.foreground=Foreground(state.with_name(state.stem+'-foreground.json'),NOW)
    def scan(self):
        while True:
            try:
                with self.lock:cutoff=self.q.state['activatedAt'];seen=set(self.q.state['seen'])
                try:items=list(actual_3d(THREED,cutoff,seen))
                except Exception:items=[]
                try:items.extend(actual_2d(local_k2_catalog(),cutoff,seen))
                except Exception:pass
                try:
                    if not (ROOT/"sim.paused").exists():items.extend(actual_sim(self.sim.catalog(cutoff),cutoff,seen,stamp))
                except Exception:pass
                try:items.extend(actual_slide(self.slide.catalog(cutoff),cutoff,seen,stamp))
                except Exception:pass
                with self.lock:self.q.ingest(items)
            except Exception as exc:print('Unified discovery unavailable:',type(exc).__name__,flush=True)
            time.sleep(10)
    def snapshot(self):
        s=self.q.snapshot();c=self.foreground.selected()
        if c:s.update(current=c,mode='foreground')
        return s
    def current(self,token=None,kind=None):
        with self.lock:
            c=self.q.selected()
            if not c or token is None or c['token']!=token or (kind is not None and c['item']['kind']!=kind):return None
            return c.copy()
    def heartbeat(self,d):
        if set(d)!={'visible','token','ready','failed'} or any(type(d[k])!=bool for k in ('visible','ready','failed')) or (d['token'] is not None and not isinstance(d['token'],str)):raise ValueError()
        with self.lock:
            if self.foreground.selected():
                self.q.heartbeat(NOW(),False)
                self.foreground.heartbeat(d['visible'],d['token'],d['ready'],d['failed'])
                return {**self.snapshot(),'nowPlaying':self.now_playing.current()}
            snapshot,shown=self.q.heartbeat(NOW(),d['visible'],d['token'],d['ready'],d['failed'])
            c=snapshot['current']
            if c and d['visible'] and d['ready'] and d['token']==c['token'] and c['item']['kind']=='3d':
                item=c['item']
                try:
                    try:prior=json.loads((THREED/'displayed.json').read_text())
                    except (OSError,ValueError):prior={}
                    if (prior.get('id'),prior.get('modelSha256'))!=(item['id'],item['sha256']):record_actual_display(item)
                except OSError as exc:print('Display ACK write unavailable:',type(exc).__name__,flush=True)
            if shown and shown['kind']=='slide':
                try:
                    out=ROOT/'slide-displayed.json';tmp=out.with_name('slide-displayed-'+uuid.uuid4().hex+'.tmp')
                    tmp.write_text(json.dumps({'id':shown['id'],'sha256':shown['sha256'],'name':shown['name'],'displayedAt':NOW()})+'\n');os.replace(tmp,out)
                except OSError as exc:print('Slide display receipt unavailable:',type(exc).__name__,flush=True)
            return {**snapshot,'nowPlaying':self.now_playing.current()}
def handler(app):
 class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def send(self,body,kind='application/json',status=200,csp=None):
        if not isinstance(body,bytes):body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        if csp:self.send_header('Content-Security-Policy',csp)
        self.end_headers();self.wfile.write(body)
    def file(self,p,kind,csp=None):
        try:return self.send(p.read_bytes(),kind,csp=csp)
        except FileNotFoundError:return self.send_error(404)
    def permitted(self):return self.headers.get('Host')=='127.0.0.1:'+str(app.port)
    def do_GET(self):
        if not self.permitted():return self.send_error(403)
        u=urllib.parse.urlsplit(self.path);query=urllib.parse.parse_qs(u.query)
        token=query.get('token',[None])[0]
        if u.path=='/status':
            with app.lock:return self.send(app.snapshot())
        if u.path=='/':return self.file(ROOT/'web'/'index.html','text/html; charset=utf-8')
        if u.path=='/station-media-presenter.mjs':return self.file(MEDIA_PRESENTER,'text/javascript')
        routes={'/controller.js':('controller.js','text/javascript'),'/art2d':('art2d.html','text/html; charset=utf-8'),'/art2d.js':('art2d.js','text/javascript'),'/art3d':('art3d.html','text/html; charset=utf-8'),'/art3d.js':('art3d.js','text/javascript'),'/artsim':('artsim.html','text/html; charset=utf-8'),'/artsim.js':('artsim.js','text/javascript'),'/artslide':('artslide.html','text/html; charset=utf-8'),'/artslide.js':('artslide.js','text/javascript'),'/music':('music.html','text/html; charset=utf-8'),'/visualizer.js':('visualizer.js','text/javascript')}
        if u.path in routes:
            n,k=routes[u.path];return self.file(ROOT/'web'/n,k)
        if u.path in ('/particle.vert','/particle.frag'):return self.file(MUSIC/u.path[1:],'text/plain')
        if u.path=='/features':return self.send(features())
        if u.path=='/foreground':return self.file(ROOT/'web'/'foreground.html','text/html; charset=utf-8')
        if u.path=='/foreground.js':return self.file(ROOT/'web'/'foreground.js','text/javascript')
        if u.path=='/foreground-meta':
            with app.lock:m=app.foreground.metadata(token)
            if m is None:return self.send_error(404)
            return self.send(m)
        if u.path=='/foreground-data':
            with app.lock:content=app.foreground.data(token)
            if content is None:return self.send_error(404)
            return self.send(content[0],content[1] if content[1]!='text/html' else 'text/plain; charset=utf-8')
        if u.path.startswith('/three/') and u.path.endswith('.js'):
            p=(THREE/u.path.removeprefix('/three/')).resolve()
            if THREE.resolve() not in p.parents or not p.is_file():return self.send_error(404)
            return self.file(p,'text/javascript')
        if u.path=='/item':
            c=app.current(token)
            if not c:return self.send_error(404)
            item=c['item'].copy();item['rotationSeconds']=35 if item['kind']=='3d' else None
            if item['kind']=='sim':item['visibleMs']=c['visibleMs']
            return self.send(item)
        if u.path=='/wiki-qr':
            c=app.current(token,'3d')
            if not c:return self.send_error(404)
            state,png=app.wiki.get(c['item'].get('name',''))
            if state=='found':return self.send(png,'image/png')
            if state=='missing':return self.send(b'','application/json',204)
            return self.send(b'','application/json',202)
        if u.path=='/slide-source':
            c=app.current(token,'slide')
            if not c:return self.send_error(404)
            try:
                item=c['item'];data=app.slide.source(item['id'])
                if len(data)!=item['sourceBytes'] or hashlib.sha256(data).hexdigest()!=item['sha256']:return self.send_error(409)
                return self.send(data,'text/plain; charset=utf-8')
            except Exception:return self.send_error(502)
        if u.path=='/sim-video':return self.sim_video(token)
        if u.path=='/glb':
            c=app.current(token,'3d')
            if not c:return self.send_error(404)
            try:
                raw=(THREED/c['item']['id']/'sculpture.glb').read_bytes()
                if hashlib.sha256(raw).hexdigest()!=c['item']['sha256']:return self.send_error(409)
                return self.send(raw,'model/gltf-binary')
            except OSError:return self.send_error(404)
        if u.path in ('/source','/render-worker.js'):
            if u.path=='/source':
                c=app.current(token,'2d')
                if not c:return self.send_error(404)
                target=K2+'/api/source/'+c['item']['id']
            else:target=K2+'/render-worker.js'
            try:
                with urllib.request.urlopen(target,timeout=10) as r:raw=r.read()
                if u.path=='/source' and hashlib.sha256(raw).hexdigest()!=c['item']['id']:return self.send_error(409)
                return self.send(raw,'text/plain' if u.path=='/source' else 'text/javascript',csp="default-src 'none'; script-src 'self' 'unsafe-eval'; connect-src 'none'; worker-src 'none'" if u.path=='/render-worker.js' else None)
            except Exception:return self.send_error(502)
        return self.send_error(404)
    def sim_video(self,token,head=False):
        c=app.current(token,'sim')
        if not c:return self.send_error(404)
        item=c['item'];upstream=None
        try:
            upstream=app.sim.video(item['id'],self.headers.get('Range'),head=head)
            status=upstream.status if hasattr(upstream,'status') else upstream.code
            if status==416:
                self.send_response(416);self.send_header('Content-Range','bytes */'+str(item['videoBytes']));self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length','0');self.end_headers();return
            size=upstream.headers.get('Content-Length','');identity=upstream.headers.get('X-Archive-Sha256')
            if status not in (200,206) or identity!=item['sha256'] or upstream.headers.get_content_type()!='video/mp4' or not size.isdigit():return self.send_error(502)
            n=int(size)
            if status==200 and n!=item['videoBytes']:return self.send_error(502)
            if status==206:
                match=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',upstream.headers.get('Content-Range',''))
                if not match:return self.send_error(502)
                a,b,total=map(int,match.groups())
                if total!=item['videoBytes'] or a>b or b>=total or n!=b-a+1:return self.send_error(502)
            self.send_response(status)
            for header in ('Content-Type','Content-Length','Content-Range','Accept-Ranges','ETag','X-Archive-Sha256'):
                if upstream.headers.get(header):self.send_header(header,upstream.headers[header])
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
            if not head:
                remaining=n
                while remaining:
                    data=upstream.read(min(262144,remaining))
                    if not data:break
                    self.wfile.write(data);remaining-=len(data)
                if remaining:self.close_connection=True
        except ValueError:return self.send_error(400)
        except (BrokenPipeError,ConnectionResetError):return
        except Exception:
            if upstream is None:return self.send_error(502)
            self.close_connection=True
        finally:
            if upstream is not None:upstream.close()
    def do_HEAD(self):
        if not self.permitted():return self.send_error(403)
        u=urllib.parse.urlsplit(self.path);token=urllib.parse.parse_qs(u.query).get('token',[None])[0]
        if u.path=='/sim-video':return self.sim_video(token,True)
        return self.send_error(404)
    def do_POST(self):
        if not self.permitted() or self.headers.get('Origin') not in (None,'http://127.0.0.1:'+str(app.port)):return self.send_error(403)
        u=urllib.parse.urlsplit(self.path);query=urllib.parse.parse_qs(u.query)
        try:n=int(self.headers.get('Content-Length','0'))
        except ValueError:return self.send_error(400)
        if u.path=='/heartbeat' and 0<n<=4096:
            try:return self.send(app.heartbeat(json.loads(self.rfile.read(n))))
            except (ValueError,TypeError,KeyError):return self.send_error(400)
        if u.path=='/archive2d' and 0<n<=12*1024*1024 and self.headers.get('Content-Type')=='image/png':
            c=app.current(query.get('token',[None])[0],'2d')
            if not c:return self.send_error(404)
            item=c['item'];target=K2+'/api/archive?'+urllib.parse.urlencode({'source':item['id'],'seed':item['seed']})
            try:
                r=urllib.request.Request(target,data=self.rfile.read(n),headers={'Origin':K2,'Content-Type':'image/png'},method='POST')
                with urllib.request.urlopen(r,timeout=30) as response:return self.send(response.read())
            except Exception:return self.send_error(502)
        return self.send_error(404)
 return Handler
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=18776);p.add_argument('--state',type=Path,default=ROOT/'queue.json');a=p.parse_args()
    app=App(a.state,a.port);server=ThreadingHTTPServer(('127.0.0.1',a.port),handler(app));threading.Thread(target=app.scan,daemon=True).start();threading.Thread(target=app.now_playing.listen,daemon=True).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
