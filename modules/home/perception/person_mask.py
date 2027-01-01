"""Per-person mask mapping, no image I/O, intended inside already-running pose worker."""
import numpy as np
import cv2

def accepted_mask(result,pose_index,crop_bounds,width,height,threshold=.50,output_shape=None):
    """The caller invokes only after original pose acceptance; use same exact crop."""
    masks=getattr(result,"segmentation_masks",None)
    if not masks or pose_index>=len(masks):return None
    x0,y0,x1,y1=map(int,crop_bounds)
    if not (0<=x0<x1<=width and 0<=y0<y1<=height):return None
    raw=np.asarray(masks[pose_index].numpy_view()).squeeze()
    if raw.ndim!=2 or not np.isfinite(raw).all():return None
    if output_shape is not None:
        w,h=map(int,output_shape);x0,x1=round(x0*w/width),round(x1*w/width);y0,y1=round(y0*h/height),round(y1*h/height);width,height=w,h
        if x1<=x0 or y1<=y0:return None
    if raw.shape!=(y1-y0,x1-x0):raw=cv2.resize(raw,(x1-x0,y1-y0),interpolation=cv2.INTER_LINEAR)
    m=np.zeros((height,width),np.uint8);m[y0:y1,x0:x1]=(raw>=threshold).astype(np.uint8)
    return m

def mask_quality(mask,landmarks,detector_box):
    H,W=mask.shape;ys,xs=np.nonzero(mask)
    if not len(xs):return {'pixels':0,'landmarkSupport':0,'visibleLandmarks':0,'boxIou':0}
    x1,y1,x2,y2=np.array(detector_box)*[W,H,W,H]
    box=[xs.min(),ys.min(),xs.max()+1,ys.max()+1]
    intersect=max(0,min(x2,box[2])-max(x1,box[0]))*max(0,min(y2,box[3])-max(y1,box[1]))
    union=(x2-x1)*(y2-y1)+(box[2]-box[0])*(box[3]-box[1])-intersect
    # Small tolerance for model landmarks located beside actual limb boundaries.
    tolerance=max(3,round(9*W/1920));margin=cv2.dilate(mask,np.ones((tolerance,tolerance),np.uint8))
    good=[(int(q['x']*W),int(q['y']*H)) for q in landmarks if min(q.get('visibility') or 0,q.get('presence') or 0)>=.55 and 0<=q['x']<1 and 0<=q['y']<1]
    return {'pixels':int(mask.sum()),'landmarkSupport':round(sum(margin[y,x]>0 for x,y in good)/max(1,len(good)),3),'visibleLandmarks':len(good),'boxIou':round(float(intersect/max(1,union)),3),'maskBoxNormalized':[float(box[0]/W),float(box[1]/H),float(box[2]/W),float(box[3]/H)]}

def encode_mask(mask,shape=(320,180)):
    """Compact ephemeral local bitmask (no colour pixels), normalized frame coords."""
    import base64
    x=cv2.resize(mask.astype(np.float32),shape,interpolation=cv2.INTER_AREA)
    # Keep a binary silhouette and dimensions explicit; use same threshold for consumer.
    b=np.packbits((x>=.5).astype(np.uint8).reshape(-1),bitorder="little")
    return {"width":int(shape[0]),"height":int(shape[1]),"encoding":"packbits-lsb-base64","bits":base64.b64encode(b).decode("ascii")}
def decode_mask(value):
    import base64
    w,h=value["width"],value["height"]
    if type(w) is not int or type(h) is not int or not 0<w<=1920 or not 0<h<=1080 or value["encoding"]!="packbits-lsb-base64":raise ValueError("mask dimensions")
    a=np.frombuffer(base64.b64decode(value["bits"],validate=True),np.uint8)
    if len(a)!=(w*h+7)//8:raise ValueError("mask length")
    return np.unpackbits(a,bitorder="little",count=w*h).reshape(h,w)

