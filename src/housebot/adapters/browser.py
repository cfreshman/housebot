"""Capability registration extracted from browser ingest. No media or capture thread."""
import hashlib, re, json
KEY=re.compile(r'^[a-z][a-z0-9-]{0,31}$')
def sha(b):return hashlib.sha256(b).hexdigest()
def integer(x,lo,hi):return type(x) is int and lo<=x<=hi

class BrowserCapabilities:
    def __init__(self, db, publish):
        self.d, self.registry = db, publish
        db.execute('CREATE TABLE IF NOT EXISTS source(id TEXT PRIMARY KEY,ownerHash TEXT NOT NULL,key TEXT NOT NULL,kind TEXT NOT NULL,doc TEXT NOT NULL,last REAL);')

    def register(self,viewer,caps):
        if not isinstance(caps,list) or not 1<=len(caps)<=8:raise ValueError('Select one to eight real capability descriptors')
        owner=sha(viewer.encode());result=[];keys=set()
        with self.d:
            for c in caps:
                key=c.get('key');kind=c.get('kind')
                if not isinstance(key,str) or not KEY.fullmatch(key) or key in keys or kind not in ('camera','microphone','display','speaker'):raise ValueError('Invalid capability')
                keys.add(key);src='browser-'+sha((viewer+'\0'+key).encode())[:24]
                doc={'key':key,'kind':kind,'transport':'paired-browser-e2e','clockSynchronization':'unverified','worldGeometryEligible':False}
                if kind=='camera':
                    if integer(c.get('width'),1,4096):doc['width']=c['width']
                    if integer(c.get('height'),1,4096):doc['height']=c['height']
                    if c.get('facingMode') in ('user','environment','left','right'):doc['facingMode']=c['facingMode']
                if kind=='microphone':
                    if integer(c.get('sampleRate'),8000,192000):doc['reportedSampleRate']=c['sampleRate']
                    if integer(c.get('channels'),1,8):doc['reportedChannels']=c['channels']
                    doc.update(sampleFormat='f32le',layout='interleaved',formatVerified=False)
                prior=self.d.execute('SELECT ownerHash,kind,doc FROM source WHERE id=?',(src,)).fetchone()
                if prior and prior[:2]!=(owner,kind):raise ValueError('Capability identity changed')
                if prior:
                    old=json.loads(prior[2])
                    if kind=='microphone' and old.get('formatVerified') is True:
                        doc.update({k:old[k] for k in ('sampleRate','channels','formatEpoch','formatVerified') if k in old})
                    if 'lastDiagnostic' in old:doc['lastDiagnostic']=old['lastDiagnostic']
                    if kind=='display' and 'surfaceRenderReceipt' in old:doc['surfaceRenderReceipt']=old['surfaceRenderReceipt']
                self.d.execute('INSERT INTO source VALUES(?,?,?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET doc=excluded.doc',(src,owner,key,kind,json.dumps(doc)))
                result.append({**doc,'sourceId':src})
        self.registry(force=True);return {'ok':True,'type':'registered','sources':result,'status':'registered-no-media'}
