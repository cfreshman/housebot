"""Class-independent local image correspondences in original pixel coordinates."""
import cv2,numpy as np
cv2.setNumThreads(1)

class Features:
    def __init__(self,image,mode='root'):
        intensity=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)if image.ndim==3 else image
        self.height,self.width=intensity.shape
        self.mode=mode
        if mode=='orb':
            detector=cv2.ORB_create(nfeatures=4000,edgeThreshold=16,fastThreshold=9)
            self.distance=cv2.NORM_HAMMING
        elif mode=='root':
            detector=cv2.SIFT_create(nfeatures=4000,contrastThreshold=.018)
            self.distance=cv2.NORM_L2
        else:raise ValueError('unknown local feature')
        kp,d=detector.detectAndCompute(intensity,None)
        self.xy=np.array([k.pt for k in kp],np.float32).reshape(-1,2)+.5
        self.size=np.array([k.size for k in kp])
        if d is not None and mode=='root':d=np.sqrt(d/np.maximum(d.sum(axis=1,keepdims=True),1e-6))
        self.d=d
    def select(self,area):
        if area.shape!=(self.height,self.width)or not area.any():raise ValueError('empty or mismatched selection')
        dist=cv2.distanceTransform(np.pad(area.astype('uint8'),1),cv2.DIST_L2,5)[1:-1,1:-1]
        u,v=np.floor(self.xy).astype(int).T
        safe=(u>=0)&(v>=0)&(u<self.width)&(v<self.height)
        margin=np.zeros_like(self.size)
        margin[safe]=dist[v[safe],u[safe]]
        enough=(.75 if self.mode=='orb'else 2.0)*self.size
        return margin>0,margin>=enough

def propose(query,selected,center,target):
    inside,core=selected
    if query.d is None or target.d is None or len(target.xy)<2 or not inside.any():return {}
    ref=np.flatnonzero(inside)
    match=cv2.BFMatcher(query.distance)
    forward=match.knnMatch(query.d[ref],target.d,k=2)
    pairs=[];seen=set()
    for a,b in forward:
        if a.distance>=.8*b.distance:continue
        ix=ref[a.queryIdx];j=a.trainIdx;src=tuple(query.xy[ix]);dest=tuple(target.xy[j])
        if src in seen or ('to',*dest)in seen:continue
        seen.add(src);seen.add(('to',*dest));pairs.append((ix,j))
    if len(pairs)<3:return {}
    ii=np.array(pairs,int)
    back=match.knnMatch(target.d[ii[:,1]],query.d,k=2)
    keep=[a.queryIdx for a,b in back if a.distance<.8*b.distance and ii[a.queryIdx,0]==a.trainIdx]
    accepted=ii[keep];candidates={}
    for name,ch in [('mask',accepted),('interior',accepted[core[accepted[:,0]]])]:
        if len(ch)<3:continue
        pts=query.xy[ch[:,0]];dest=target.xy[ch[:,1]]
        cv2.setRNGSeed(20261229)
        tr,con=cv2.estimateAffinePartial2D(pts,dest,method=cv2.RANSAC,ransacReprojThreshold=3.,
                                              maxIters=2000,confidence=.999,refineIters=10)
        if tr is None:continue
        fit=pts@tr[:,:2].T+tr[:,2];err=np.linalg.norm(fit-dest,axis=1)
        which=con.ravel().astype(bool)&(err<=3.)
        if which.sum()<3:continue
        u=pts[which];v=dest[which];p=np.asarray(center)@tr[:,:2].T+tr[:,2]
        hull=cv2.convexHull(u.astype('float32'))
        candidates[name]=dict(inliers=int(which.sum()),matches=len(ch),features=int(inside.sum()),coreFeatures=int(core.sum()),
            mapped=p.tolist(),matrix=tr.tolist(),supportFootprint=float(cv2.contourArea(hull)),
            centerSupportSignedPx=float(cv2.pointPolygonTest(hull,tuple(float(x)for x in center),True)),
            medianResidualPx=float(np.median(err[which])),strictlyInside=int(core[ch[which,0]].sum()),
            dest=v.tolist())
    return candidates
