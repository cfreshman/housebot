"""Seated/occluded discovery: generic overlapping crop consensus, no exposure changes."""
from rtmdet_person_detector import PersonDetector,PersonTracks,_iou
def tiled_person_proposals(detector,image,low=.25,high=.45,base=None):
    h,w=image.shape[:2]
    full,full_weak=base if base is not None else detector.detect(image,low,high)
    regions=[(0,0,.6,1),(.2,0,.8,1),(.4,0,1,1),(0,0,.6,.72),(.4,0,1,.72),(0,.28,.6,1),(.4,.28,1,1)]
    observations=[]
    for idx,(x0,y0,x1,y1) in enumerate(regions):
        a,b,c,d=int(x0*w),int(y0*h),int(x1*w),int(y1*h)
        strong,weak=detector.detect(image[b:d,a:c],min(low,.20),high)
        for box,score in strong+weak:
            x,y,xx,yy=box
            if (a>0 and x<=2) or (b>0 and y<=2) or (c<w and xx>=c-a-2) or (d<h and yy>=d-b-2):continue
            observations.append(((x+a,y+b,xx+a,yy+b),score,idx))
    clusters=[]
    for box,score,idx in sorted(observations,key=lambda q:q[1],reverse=True):
        found=next((g for g in clusters if _iou(box,g[0][0])>=.32),None)
        if found is None:clusters.append([(box,score,idx)])
        else:found.append((box,score,idx))
    promoted=list(full);weak_out=list(full_weak);meta=[]
    for cluster in clusters:
        box,score,_=cluster[0]
        votes={idx for _,s,idx in cluster if s>=.33}
        margin=min(box[0],box[1],w-box[2],h-box[3])
        same_full=any(_iou(box,b)>.35 for b,_ in full)
        accepted=not same_full and score>=.40 and len(votes)>=2 and margin>=min(w,h)*.007
        if accepted:
            promoted.append((box,max(score,high)))
            meta.append({'box':list(box),'raw_score':float(score),'tile_votes':len(votes),'promotion':'multi_roi_consensus'})
        elif not same_full and score>=low:
            weak_out.append((box,min(score,high-.001)))
    return promoted,weak_out,meta
def partial_upper_body(landmarks):
    conf=lambda i:min(landmarks[i].presence or 0,landmarks[i].visibility or 0)
    face=max(conf(0),min(conf(7),conf(8)))
    shoulder=max(conf(11),conf(12))
    both_shoulders=min(conf(11),conf(12))
    arm=max(min(conf(11),conf(13)),min(conf(12),conf(14)))
    torso=max(min(conf(11),conf(23)),min(conf(12),conf(24)))
    upper=sum(conf(i)>.50 for i in (0,7,8,11,12,13,14,15,16))
    heads=[landmarks[i] for i in (0,7,8) if conf(i)>.5]
    shoulders=[landmarks[i] for i in (11,12) if conf(i)>.5]
    geom=bool(heads and shoulders and min(s.y for s in shoulders)>min(q.y for q in heads)-.05)
    good=bool(face>.60 and shoulder>.60 and (both_shoulders>.5 or arm>.5 or torso>.5) and upper>=5 and geom)
    return good,upper
class SeatedTracks(PersonTracks):
    def __init__(self):
        super().__init__(pose_ttl=1.5,strong_ttl=120.)



def local_track_person_proposals(detector,image,trackset,strong,weak,low=.25,high=.45):
    """Recheck current confirmed tracks at their own scale, independent of room layout."""
    h,w=image.shape[:2]
    strong=list(strong);weak=list(weak)
    for track in trackset.tracks.values():
        box=track['box']
        if any(_iou(box,b)>=.20 for b,_ in strong):continue
        x,y,x1,y1=box
        side=max(x1-x,y1-y)*2.6
        cx,cy=(x+x1)/2,(y+y1)/2
        a=max(0,int(cx-side/2));b=max(0,int(cy-side/2))
        c=min(w,int(cx+side/2));d=min(h,int(cy+side/2))
        rr,ww=detector.detect(image[b:d,a:c],low,high)
        for boxes,dest in ((rr,strong),(ww,weak)):
            for p,score in boxes:
                u,v,uu,vv=p;q=(a+u,b+v,a+uu,b+vv)
                if _iou(q,box)>=.20:
                    dest.append((q,score))
    return strong,weak
