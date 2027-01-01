"""Optional bounded native RGB side-channel for the existing snapshot producer.
No camera/decoder ownership; only metadata on disk. Per-source 4 slots in Windows
named shared memory, matched to the existing JPEG hash and exact source clocks."""
import hashlib, json, mmap, pathlib, re, time, uuid
import numpy as np, cv2

SLOTS=4
def sha(b):return hashlib.sha256(b).hexdigest()
def source_ok(source):return bool(re.fullmatch(r'[A-Za-z0-9_-]{1,80}',source))
def identity(meta):
    c=meta['captureClock']
    keys=('transportEpoch','decoderEpoch','sourcePts','sourceTimebaseNumerator','sourceTimebaseDenominator')
    if not all(c.get(k) is not None for k in keys):raise ValueError('exact clock identity missing')
    return [meta['source'],meta['observedAt'],meta['sha256'],*[c[k] for k in keys]]
def receipt(meta, raw, width, height):
    if not source_ok(meta['source']) or width!=meta['sourceFrameWidth'] or height!=meta['sourceFrameHeight'] or len(raw)!=width*height*3:raise ValueError('native dimensions mismatch')
    return dict(parentIdentity=identity(meta),width=width,height=height,sha256=sha(raw),format='rgb24')
def verify(meta, native_receipt, raw):
    if native_receipt['parentIdentity']!=identity(meta) or native_receipt['format']!='rgb24':raise ValueError('wrong native frame')
    w,h=native_receipt['width'],native_receipt['height']
    if [w,h]!=[meta['sourceFrameWidth'],meta['sourceFrameHeight']] or len(raw)!=w*h*3 or sha(raw)!=native_receipt['sha256']:raise ValueError('native frame integrity mismatch')
    return np.frombuffer(raw,np.uint8).reshape(h,w,3)
def wants(root,source,now=None):
    now=time.time() if now is None else now
    try:
        d=json.loads((pathlib.Path(root)/f'{source}.request.json').read_text())
        return d['source']==source and now<=float(d['expiresUnix'])<=now+5
    except (OSError,ValueError,KeyError,TypeError):return False
def request_native(root, source, seconds=3):
    """Explicit short-lived lease; caller renews only while consuming this source."""
    if not source_ok(source) or not 0<seconds<=5:raise ValueError('invalid native demand')
    root=pathlib.Path(root)
    if not root.is_dir():return False  # producer not running; no implicit service startup
    path=root/f'{source}.request.json';tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        tmp.write_text(json.dumps({'source':source,'expiresUnix':time.time()+seconds}))
        tmp.replace(path)
        return True
    finally:
        if tmp.exists():tmp.unlink()
class NativeRing:
    def __init__(self,root,source):
        if not source_ok(source):raise ValueError('invalid source')
        self.root=pathlib.Path(root);self.source=source;self.epoch=uuid.uuid4().hex;self.maps={};self.seq=0
    def close(self):
        for mm in self.maps.values():mm.close()
        self.maps.clear()
    def publish(self,meta,raw,width,height):
        if not wants(self.root,self.source):
            self.close();return None
        r=receipt(meta,raw,width,height);slot=self.seq%SLOTS;self.seq+=1
        tag=f'housebot_native_{self.source}_{self.epoch}_{slot}_{width}_{height}'
        key=(slot,width,height)
        for k in list(self.maps):
            if k[0]==slot and k!=key:self.maps.pop(k).close()
        if key not in self.maps:self.maps[key]=mmap.mmap(-1,len(raw),tagname=tag,access=mmap.ACCESS_WRITE)
        mm=self.maps[key];mm.seek(0);mm.write(raw)
        r.update(tag=tag,slot=slot,proof='same decoded buffer as parent snapshot')
        path=self.root/f'{self.source}.{slot}.json';tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(r,separators=(',',':')));tmp.replace(path)
        return r
def read_native(root,meta):
    source=meta['source']
    if not source_ok(source):raise ValueError('invalid source')
    for slot in range(SLOTS):
        path=pathlib.Path(root)/f'{source}.{slot}.json'
        try:
            r=json.loads(path.read_text())
            if r['parentIdentity']!=identity(meta):continue
            w,h=r['width'],r['height']
            if [w,h]!=[meta['sourceFrameWidth'],meta['sourceFrameHeight']]:continue
            if not re.fullmatch(r'housebot_native_'+re.escape(source)+r'_[a-f0-9]{32}_'+str(slot)+r'_'+str(w)+r'_'+str(h),r['tag']):continue
            with mmap.mmap(-1,w*h*3,tagname=r['tag'],access=mmap.ACCESS_READ) as mm:raw=mm.read()
            if r!=json.loads(path.read_text()):continue
            return verify(meta,r,raw),r
        except (OSError,ValueError,KeyError,TypeError):continue
    return None
def roi_native(meta,r,raw,uv,valid):
    from joint_pose_geometry import rectify
    return rectify(verify(meta,r,raw),uv,valid)



