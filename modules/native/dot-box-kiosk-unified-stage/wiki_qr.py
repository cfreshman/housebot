"""Local-only QR cache; only generated object names go to Wikimedia."""
import base64,hashlib,json,os,re,subprocess,sys,threading,time,urllib.parse,urllib.request
from pathlib import Path
API='https://en.wikipedia.org/w/api.php'
UA='TurtleHaresKiosk/1.0 (https://github.com/cfreshman/turtle-hares; local display)'
DESCRIPTORS={'antique','vintage','ancient','historic','historical','decorative','ornamental','wooden','wood','brass','bronze','copper','ceramic','terracotta','porcelain','iron','steel','silver','golden','stone','marble','carved','painted','miniature'}
SUFFIX={'figurine','statue','specimen','model','shell'}
def norm(s):return ' '.join(re.findall(r'\w+',s.casefold(),flags=re.UNICODE))
def names(name):
    # Try exact title/redirect first. Only discard physical depiction adjectives,
    # not species, place, nationality, or other identifying qualifiers.
    name=' '.join(name.split());result=[name];words=name.split()
    while len(words)>1 and words[0].casefold() in DESCRIPTORS:
        words=words[1:];result.append(' '.join(words))
    if len(words)>1 and words[-1].casefold() in SUFFIX:result.append(' '.join(words[:-1]))
    return list(dict.fromkeys(result))
def request(params):
    q=urllib.parse.urlencode({'action':'query','format':'json','formatversion':2,**params})
    req=urllib.request.Request(API+'?'+q,headers={'User-Agent':UA,'Accept':'application/json'})
    with urllib.request.urlopen(req,timeout=12) as r:data=json.load(r)
    if not isinstance(data.get('query'),dict):raise ValueError('Wikipedia query unavailable')
    return data['query']
def article(page):
    if not isinstance(page,dict) or page.get('ns')!=0 or page.get('missing') or page.get('invalid') or 'disambiguation' in page.get('pageprops',{}):return None
    url=page.get('fullurl');parsed=urllib.parse.urlsplit(url or '')
    if parsed.scheme!='https' or parsed.netloc!='en.wikipedia.org' or not parsed.path.startswith('/wiki/') or parsed.query or parsed.fragment:return None
    return {'url':url,'title':page['title']}
def resolve(name,query=request):
    if not isinstance(name,str) or not name.strip():return None
    variants=names(name)
    for candidate in variants:
        q=query({'titles':candidate,'redirects':1,'prop':'info|pageprops','inprop':'url','ppprop':'disambiguation'})
        pages=q.get('pages',[])
        if len(pages)==1:
            page=pages[0];a=article(page)
            if a:
                # A direct exact title or an explicitly returned Wikipedia redirect.
                target=norm(page['title']);direct=target==norm(candidate)
                redirect=any(norm(r.get('from',''))==norm(candidate) for r in q.get('redirects',[]))
                normalized=any(norm(r.get('from',''))==norm(candidate) and norm(r.get('to',''))==target for r in q.get('normalized',[]))
                if direct or redirect or normalized:return a
    # Search can discover spelling/punctuation variants and aliases. Never take
    # an arbitrary first search result: require the actual title or redirect alias
    # to normalize to an exact candidate; then revalidate the article itself.
    for candidate in variants:
        search=query({'list':'search','srsearch':candidate,'srnamespace':0,'srlimit':8,'srprop':'redirecttitle'})
        for row in search.get('search',[]):
            if norm(row.get('title',''))!=norm(candidate) and norm(row.get('redirecttitle',''))!=norm(candidate):continue
            q=query({'pageids':row['pageid'],'prop':'info|pageprops','inprop':'url','ppprop':'disambiguation'})
            if len(q.get('pages',[]))==1:
                a=article(q['pages'][0])
                if a:return a
    return None
def encode(url):
    # The existing installed native OpenCV QR encoder, used in a short child
    # process so the viewer server need not retain OpenCV/GPU-related memory.
    command=[sys.executable,'-B',str(Path(__file__).resolve()),'--encode',url]
    result=subprocess.run(command,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
    if not result.stdout.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('Invalid local QR')
    return result.stdout
def encode_child(url):
    import cv2
    import numpy as np
    from PIL import Image
    matrix=cv2.QRCodeEncoder_create().encode(url)
    # Four-module white quiet zone even if encoder already adds some margin.
    matrix=np.pad(matrix,4,constant_values=255)
    img=Image.fromarray(matrix).convert('L')
    img=img.resize((img.width*8,img.height*8),Image.Resampling.NEAREST)
    img.save(sys.stdout.buffer,format='PNG')
class TitleCache:
    def __init__(self,root,lookup=resolve,encoder=encode):
        self.root=Path(root);self.lookup=lookup;self.encoder=encoder;self.lock=threading.Lock();self.pending=set();self.retry={};self.memory={}
    def key(self,name):return hashlib.sha256(' '.join(name.casefold().split()).encode()).hexdigest()
    def get(self,name):
        if not isinstance(name,str) or not name.strip():return 'missing',None
        key=self.key(name)
        with self.lock:
            if key in self.memory:return self.memory[key]
            try:
                value=json.loads((self.root/(key+'.json')).read_text())
                if value.get('key')==key:
                    if value['status']=='missing':self.memory[key]=('missing',None);return self.memory[key]
                    if value['status']=='found':
                        qr=base64.b64decode(value['png'],validate=True)
                        if qr.startswith(b'\x89PNG\r\n\x1a\n') and hashlib.sha256(qr).hexdigest()==value['sha256']:
                            self.memory[key]=('found',qr);return self.memory[key]
            except (OSError,ValueError,KeyError,TypeError):pass
            if key not in self.pending and self.retry.get(key,0)<=time.monotonic():
                self.pending.add(key);threading.Thread(target=self._resolve,args=(name,key),daemon=True).start()
            return 'pending',None
    def _resolve(self,name,key):
        try:
            a=self.lookup(name)
            if a:
                qr=self.encoder(a['url']);row={'key':key,'name':name,'status':'found',**a,'png':base64.b64encode(qr).decode(),'sha256':hashlib.sha256(qr).hexdigest()}
                state=('found',qr)
            else:row={'key':key,'name':name,'status':'missing'};state=('missing',None)
            self.root.mkdir(parents=True,exist_ok=True)
            tmp=self.root/(key+'.'+str(threading.get_ident())+'.tmp');tmp.write_text(json.dumps(row,ensure_ascii=False)+'\n');os.replace(tmp,self.root/(key+'.json'))
            with self.lock:self.memory[key]=state
        except Exception:
            # Network/server errors do not become a false negative. Keep the
            # existing display and retry only if the item is still requested.
            with self.lock:self.retry[key]=time.monotonic()+30
        finally:
            with self.lock:self.pending.discard(key)
if __name__=='__main__' and len(sys.argv)==3 and sys.argv[1]=='--encode':encode_child(sys.argv[2])
