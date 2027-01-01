"""Local host portrait: exact same-frame person mask and dimmed crop."""
from dataclasses import dataclass
import math
import cv2
import numpy as np

@dataclass
class Candidate:
    source:str
    epoch:str
    sequence:int
    captured:float
    frame:np.ndarray
    mask:np.ndarray
    confidence:float
    face:tuple|None=None # observed face box in original frame coordinates
    front:float=0. # current-frame front-facing landmark evidence, not identity


def bounds(mask):
    y,x=np.nonzero(mask)
    if not len(x):return None
    return np.array([x.min(),y.min(),x.max()+1,y.max()+1],dtype=float)



def select_person(masks, previous_box=None):
    """Continuity association using normalized bounding-box overlap, not identity inference."""
    boxes=[]
    for m in masks:
        b=bounds(m>=.5)
        boxes.append(None if b is None else b/np.array([m.shape[1],m.shape[0],m.shape[1],m.shape[0]],dtype=float))
    if len(boxes)==1:return (0,boxes[0]) if boxes[0] is not None else (None,None)
    if previous_box is None:return None,None
    def iou(b):
        if b is None:return 0.
        lo=np.maximum(b[:2],previous_box[:2]);hi=np.minimum(b[2:],previous_box[2:]);inter=float(np.prod(np.maximum(0,hi-lo)))
        area=float(np.prod(b[2:]-b[:2])+np.prod(previous_box[2:]-previous_box[:2])-inter)
        return inter/area if area>0 else 0.
    ranked=sorted(range(len(boxes)),key=lambda i:iou(boxes[i]),reverse=True)
    if not ranked or iou(boxes[ranked[0]])<.25 or len(ranked)>1 and iou(boxes[ranked[0]])-iou(boxes[ranked[1]])<.15:return None,None
    i=ranked[0];return i,boxes[i]

def inspect(c,mode,now):
    if mode not in ('full','face') or not 0<=now-c.captured<=.45:return None
    if c.frame.dtype!=np.uint8 or c.frame.ndim!=3 or c.frame.shape[2]!=3 or c.mask.shape!=c.frame.shape[:2]:return None
    if not np.all(np.isfinite(c.mask)) or not math.isfinite(c.confidence) or not 0<c.confidence<=1:return None
    m=c.mask>=.5;box=bounds(m)
    if box is None:return None
    h,w=m.shape;area=float(m.mean());x0,y0,x1,y1=box
    if not .0005<=area<=.85:return None
    # Favor complete, large, confidently segmented views. The area term
    # saturates so a head near a camera doesn't defeat a complete body.
    border=sum((x0<=2,y0<=2,x1>=w-2,y1>=h-2))
    fullness=min(1.,(y1-y0)/max(1.,2.2*(x1-x0)))
    if mode=='face':
        if c.face is None:return None
        f=np.asarray(c.face,dtype=float)
        if f.shape!=(4,) or not np.isfinite(f).all():return None
        a,b,d,e=f
        if not (0<=a<d<=w and 0<=b<e<=h):return None
        patch=m[int(b):math.ceil(e),int(a):math.ceil(d)]
        if patch.size==0 or patch.mean()<.5:return None
        box=f;area=(d-a)*(e-b)/(w*h);border=sum((a<=2,b<=2,d>=w-2,e>=h-2));fullness=1.
        # Face mode is a head cutout, not an unbounded portrait of the torso.
        face_region=np.zeros_like(m);padx=.3*(d-a);pady=.28*(e-b)
        face_region[max(0,int(b-pady)):min(h,math.ceil(e+pady)),max(0,int(a-padx)):min(w,math.ceil(d+padx))]=True
        m=m&face_region
    score=float(c.confidence*(.15+math.sqrt(area*w*h/(.12*960*540)))*(.45**border)*(.6+.4*fullness)*(1.+.75*max(0.,min(1.,c.front))))
    return score,box,m

class Director:
    def __init__(self,width=540,height=960,margin=.12):
        self.width,self.height,self.margin=width,height,margin
        self.current=None;self.current_epoch=None;self.last_mode=None;self.challenger=None;self.wins=0;self.crop=None;self.last_sequence=-1;self.challenger_frame=None;self.challenger_at=None;self.last_render_key=None;self.last_render=None;self.last_good_at=None
    def reset(self):
        self.current=None;self.current_epoch=None;self.last_mode=None;self.challenger=None;self.wins=0;self.crop=None;self.last_sequence=-1;self.challenger_frame=None;self.challenger_at=None;self.last_render_key=None;self.last_render=None;self.last_good_at=None
    def frame(self,candidates,mode,now):
        if mode=='none':self.reset();return None
        if mode not in ('full','face'):raise ValueError('invalid view mode')
        if mode!=self.last_mode:self.reset();self.last_mode=mode
        eligible={}
        for c in candidates:
            q=inspect(c,mode,now)
            if q is not None and (c.source not in eligible or q[0]>eligible[c.source][1][0]):eligible[c.source]=(c,q)
        if not eligible:
            # A brief detector miss should not erase source/crop continuity.
            # No stale image returned: the receiver owns visual hold/release.
            if self.last_good_at is None or now-self.last_good_at>1.2:self.reset();self.last_mode=mode
            return None
        self.last_good_at=now
        best=max(eligible,key=lambda key:eligible[key][1][0])
        if self.current not in eligible:self.current=best;self.crop=None;self.current_epoch=None;self.challenger=None;self.wins=0
        elif best!=self.current and eligible[best][1][0]>1.18*eligible[self.current][1][0]:
            frame_key=(eligible[best][0].epoch,eligible[best][0].sequence)
            if self.challenger==best and self.challenger_at is not None and now-self.challenger_at<=2.5:
                if frame_key!=self.challenger_frame:self.wins+=1;self.challenger_at=now
            else:self.challenger=best;self.wins=1;self.challenger_at=now
            self.challenger_frame=frame_key
            if self.wins>=3:self.current=best;self.crop=None;self.current_epoch=None;self.wins=0;self.challenger=None;self.challenger_at=None
        elif self.challenger in eligible or self.challenger_at is None or now-self.challenger_at>2.5:
            # A missing low-rate alternate observation is not a losing observation.
            # Forget the challenge on fresh contrary evidence or expiration, not
            # on every native frame between the alternate's sampling intervals.
            self.wins=0;self.challenger=None;self.challenger_at=None
        c,(score,box,m)=eligible[self.current]
        if self.current_epoch!=c.epoch:self.current_epoch=c.epoch;self.crop=None;self.last_sequence=-1
        if c.sequence<self.last_sequence:return None
        self.last_sequence=c.sequence
        render_key=(c.source,c.epoch,c.sequence,mode)
        if render_key==self.last_render_key and self.last_render is not None:return self.last_render
        x0,y0,x1,y1=box;cx=(x0+x1)/2;cy=(y0+y1)/2;bw=x1-x0;bh=y1-y0
        aspect=self.width/self.height;target_h=max(bh*(1+2*self.margin),bw*(1+2*self.margin)/aspect);target=np.array([cx,cy,target_h],dtype=float)
        if self.crop is None:self.crop=target.copy()
        else:self.crop+=(target-self.crop)*.3
        # Exact mask must fit even on a fast movement; never clip due to smoothing.
        self.crop[2]=max(self.crop[2],2*max(abs(y0-self.crop[1]),abs(y1-self.crop[1]))*(1+self.margin),2*max(abs(x0-self.crop[0]),abs(x1-self.crop[0]))/aspect*(1+self.margin))
        cx,cy,ch=self.crop;scale=self.height/ch
        A=np.array([[scale,0,self.width/2-cx*scale],[0,scale,self.height/2-cy*scale]],dtype=float)
        # The owner requested a dim real room behind the person. Preserve sharp
        # foreground detail; soften only the inward mask boundary in output pixels.
        # The dim background uses the same exact source frame and crop as the mask.
        distance=cv2.distanceTransform(m.astype(np.uint8),cv2.DIST_L2,5)
        soft=np.clip(distance*scale/1.5,0.,1.).astype(np.float32)
        soft=soft*soft*(3.-2.*soft)
        brightness=.15+.85*soft
        src=np.rint(c.frame.astype(np.float32)*brightness[...,None]).astype(np.uint8)
        video=cv2.warpAffine(src,A,(self.width,self.height),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=(0,0,0))
        alpha=cv2.warpAffine(soft,A,(self.width,self.height),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=0)
        self.last_render_key=render_key
        self.last_render=video,{'source':c.source,'epoch':c.epoch,'sequence':c.sequence,'score':round(score,4),'frontScore':round(c.front,3),'personPixels':int(np.count_nonzero(m)),'mode':mode,'bodyBox':box.tolist(),'maskFraction':float(np.mean(alpha>.5)),'crop':self.crop.tolist()}
        return self.last_render



