"""Candidate scheduler for exact current-frame segmentation; inactive until replay/live gates pass."""
import importlib.util, hashlib,time,cv2,numpy as np
from pathlib import Path
_spec=importlib.util.spec_from_file_location('dirty_regions',Path(__file__).with_name('dirty_regions.py'));_dr=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(_dr)
class DirtyScheduler:
    def __init__(self):self.previous=None;self.generation=None;self.full=-1e9;self.any=-1e9;self.pending=[]
    def choose(self,raw,tracks,now,generation,stable,force=False,base_interval=1.5):
        image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_GRAYSCALE);current=_dr.gray(image) if image is not None else None
        gen_same=generation==self.generation;self.generation=generation;previous=self.previous;self.previous=current
        if not gen_same:self.pending=[]
        static=bool(tracks) and all(t.get('known_static') and t.get('confirmed') for t in tracks.values())
        boxes=[]
        for t in tracks.values():
            mask=t.get('mask');x,y,w,h=cv2.boundingRect(mask);H,W=mask.shape
            if w and h:boxes.append([x/W,y/H,(x+w)/W,(y+h)/H])
        reason='none';regions=[];diag={}
        if current is not None and previous is not None:reason,regions,diag=_dr.dirty(previous,current,boxes,stable,gen_same)
        # Keep existing full-frame cadence for nonstatic/tentative tracks, or uncertain registration.
        if force or not gen_same or not stable or reason in ('camera-motion','registration-unverified') or now-self.full>=(4.5 if static else base_interval):
            self.pending=[];return 'full',None,reason,diag
        if not static:return 'skip',None,reason,diag
        if regions:
            self.pending.extend(regions)
            while True:
                merged=False
                for i in range(len(self.pending)):
                    for j in range(i+1,len(self.pending)):
                        if _dr.overlap(self.pending[i],self.pending[j])>0:
                            self.pending[i]=_dr.union(self.pending[i],self.pending.pop(j));merged=True;break
                    if merged:break
                if not merged:break
            if len(self.pending)>2 or sum(map(_dr.area,self.pending))>.58:self.pending=[[0,0,1,1]]
        if not self.pending or now-self.any<base_interval:return 'skip',None,reason,diag
        if len(self.pending)!=1 or _dr.area(self.pending[0])>.45:
            self.pending=[];return 'full',None,reason,diag
        # Only a single contextual ROI per interval. Expand tiny crops to minimum 160x160 source pixels.
        b=self.pending.pop();return 'crop',b,reason,diag
    def did_infer(self,kind,now):
        self.any=now
        if kind=='full':self.full=now

def crop_segment(segment,src,m,raw,bounds):
    """Map cropped-frame model evidence to exact original frame. Never imply outside crop was inspected."""
    image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
    if image is None or image.shape[:2]!=(m['height'],m['width']):raise ValueError('crop decode/dimensions')
    H,W=image.shape[:2];x,y=int(bounds[0]*W),int(bounds[1]*H);r,b=int(np.ceil(bounds[2]*W)),int(np.ceil(bounds[3]*H));cx=(x+r)//2;cy=(y+b)//2
    if r-x<160:x=max(0,cx-80);r=min(W,x+160);x=max(0,r-160)
    if b-y<160:y=max(0,cy-80);b=min(H,y+160);y=max(0,b-160)
    crop=image[y:b,x:r];h,w=crop.shape[:2];ok,jpeg=cv2.imencode('.jpg',crop,[cv2.IMWRITE_JPEG_QUALITY,94]);assert ok;cropraw=jpeg.tobytes();sha=hashlib.sha256(cropraw).hexdigest()
    d,info=segment(src,m|{'width':w,'height':h,'sha256':sha},cropraw);out=[]
    for a in d:
        x0,y0,x1,y1=a['bboxNormalized']
        # Reject crop-edge truncation except actual source image edges; periodic full scan will see it.
        if (x>0 and x0<.025) or (y>0 and y0<.025) or (r<W and x1>.975) or (b<H and y1>.975):continue
        box=[(x+x0*w)/W,(y+y0*h)/H,(x+x1*w)/W,(y+y1*h)/H];poly=[[[float((x+u*w)/W),float((y+v*h)/H)] for u,v in p] for p in a['contoursNormalized']]
        runs=[];rr=a['maskRle'];assert rr['width']==w and rr['height']==h
        for start,length in rr['runs']:
            while length:
                row,off=divmod(start,w);n=min(length,w-off);runs.append([(y+row)*W+x+off,n]);start+=n;length-=n
        assert sum(n for _,n in runs)==a['maskPixels']
        out.append(a|{'bboxNormalized':box,'contoursNormalized':poly,'maskRle':{'encoding':rr['encoding'],'width':W,'height':H,'runs':runs},'detectionRegion':{'bboxNormalized':[x/W,y/H,r/W,b/H],'sourceFrameSha256':m['sha256'],'cropSha256':sha,'coverage':'regional-only'}})
    return out,info|{'detectionScope':'region','cropBoundsPx':[x,y,r,b],'cropSha256':sha,'sourceFrameSha256':m['sha256'],'cropBytes':len(cropraw),'sourceBytes':len(raw)}

