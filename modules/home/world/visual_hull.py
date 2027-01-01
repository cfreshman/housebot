"""Bounded visual hull from two current verified person masks and triangulated joint bounds.
No extra model, no raw imagery, no inference of invisible surfaces beyond joint-guided prior.
"""
import numpy as np,cv2
try:
    from .camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv
except ImportError:
    from camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv

from scipy import ndimage
from skimage.measure import marching_cubes
from person_mask import decode_mask

def project(P,cam,B):
    R=np.array(cam['R_world_to_camera']);C=np.array(cam['position_display']);q=(P-C)@B.T@R.T;valid=q[:,2]>.06
    if uses_shared_projection(cam):return camera_points_to_uv(q,cam)
    z=np.maximum(q[:,2],1e-6);x=q[:,:2]/z[:,None];l=np.linalg.norm(x,axis=1);theta=np.arctan(l);rad=theta+cam['k']*theta**3;pix=x*(rad/np.maximum(l,1e-9))[:,None]*cam['f']
    stretch=cam.get('stretch',0);target=np.abs(pix[:,0]/960)
    hi=np.full(len(P),min(1,np.sqrt(1/(3*stretch))) if stretch>0 else 1.);lo=np.zeros(len(P))
    valid&=target<=hi*(1-stretch*hi*hi)+1e-8
    for _ in range(18):
        m=(lo+hi)/2;keep=m*(1-stretch*m*m)<target;lo=np.where(keep,m,lo);hi=np.where(keep,hi,m)
    raw=np.sign(pix[:,0])*(lo+hi)/2*960
    u=(raw+cam['cx'])/1920;v=(pix[:,1]+cam['cy'])/1080;valid&=(u>=0)&(u<1)&(v>=0)&(v<1)
    return np.column_stack([u,v]),valid

LINKS=[('head','neck'),('neck','pelvis'),('neck','left_0'),('neck','right_0'),('left_0','left_1'),('left_1','left_2'),('right_0','right_1'),('right_1','right_2'),('pelvis','left_leg_0'),('pelvis','right_leg_0'),('left_leg_0','left_leg_1'),('left_leg_1','left_leg_2'),('left_leg_2','left_leg_3'),('right_leg_0','right_leg_1'),('right_leg_1','right_leg_2'),('right_leg_2','right_leg_3')]
def build_hull(joints,masks,cams,B,step=.065,dilation=1,quality_check=True):
    if len(masks)!=2 or len(cams)!=2:return None
    J={k:np.asarray(v,float) for k,v in joints.items() if np.shape(v)==(3,) and np.isfinite(v).all()}
    if not all(k in J for k in ('neck','pelvis','left_0','right_0')):return None
    width=float(np.linalg.norm(J['left_0']-J['right_0']));torso=np.linalg.norm(J['neck']-J['pelvis'])
    if not .22<=width<=1.4 or not .35<=torso<=1.75:return None
    radius=max(.22,min(.78,width*.72+.14));Q=np.array(list(J.values()));lo=Q.min(0)-radius;hi=Q.max(0)+radius
    dims=np.ceil((hi-lo)/step).astype(int)+1
    if np.prod(dims)>280000:step*=float((np.prod(dims)/280000)**(1/3));dims=np.ceil((hi-lo)/step).astype(int)+1
    axes=[(lo[i]+np.arange(dims[i])*step).astype(np.float32) for i in range(3)]
    prior_grid=np.zeros(tuple(dims),bool)
    def capsule(x,y,r):
        x,y=np.asarray(x,np.float32),np.asarray(y,np.float32)
        imin=np.maximum(0,np.floor((np.minimum(x,y)-r-lo)/step).astype(int));imax=np.minimum(dims,np.ceil((np.maximum(x,y)+r-lo)/step).astype(int)+1)
        if np.any(imax<=imin):return
        slices=tuple(slice(int(a),int(b)) for a,b in zip(imin,imax));X,Y,Z=np.ix_(*(axes[i][slices[i]] for i in range(3)));dx,dy,dz=X-x[0],Y-x[1],Z-x[2];ab=y-x
        t=np.clip((dx*ab[0]+dy*ab[1]+dz*ab[2])/max(1e-8,float(ab@ab)),0,1)
        prior_grid[slices]|=(dx-t*ab[0])**2+(dy-t*ab[1])**2+(dz-t*ab[2])**2<=r*r
    for a,b in LINKS:
        if a not in J or b not in J:continue
        r=radius if 'neck' in (a,b) or 'pelvis' in (a,b) else max(.18,radius*.6)
        capsule(J[a],J[b],r)
    for j in J.values():capsule(j,j,max(.18,radius*.6))
    idx=np.argwhere(prior_grid);P=np.column_stack([axes[i][idx[:,i]] for i in range(3)]);priorCount=len(P)
    valid=np.ones(priorCount,bool);per_view=[]
    for m,c in zip(masks,cams):
        m=decode_mask(m) if isinstance(m,dict) else np.asarray(m,np.uint8);H,W=m.shape
        dilated=cv2.dilate(m,np.ones((2*dilation+1,2*dilation+1),np.uint8)) if dilation else m
        uv,inside=project(P,c,B);x=np.clip((uv[:,0]*W).astype(int),0,W-1);y=np.clip((uv[:,1]*H).astype(int),0,H-1);hit=inside&(dilated[y,x]>0)
        per_view.append(int(hit.sum()));valid&=hit
    field=np.zeros(tuple(dims),bool)
    field[tuple(idx[valid].T)]=True
    if int(field.sum())<20:return None
    labels,n=ndimage.label(field);counts=np.bincount(labels.ravel());counts[0]=0;keep=np.flatnonzero(counts>=max(5,counts.max()*.04));field=np.isin(labels,keep)
    if field.sum()<20:return None
    # Surface of view intersection only. Mild smoothing for quantization, not completion.
    field=ndimage.gaussian_filter(np.pad(field.astype(float),1),.55)
    verts,faces,_,_=marching_cubes(field,level=.5,spacing=(step,step,step),allow_degenerate=False)
    verts+=lo-step;faces=faces.astype(int)
    projected=[]
    for m,c in zip(masks,cams) if quality_check else []:
        m=decode_mask(m) if isinstance(m,dict) else np.asarray(m,np.uint8);H,W=m.shape;uv,ok=project(verts,c,B);p=np.zeros_like(m);px=np.clip(np.round(uv[:,0]*W).astype(int),0,W-1);py=np.clip(np.round(uv[:,1]*H).astype(int),0,H-1)
        for tri in faces:
            if not ok[tri].all():continue
            cv2.fillConvexPoly(p,np.c_[px[tri],py[tri]].astype(np.int32),1)
        intersection=int((p&m).sum());union=int((p|m).sum());projected.append({'silhouetteIou':round(intersection/max(1,union),3),'maskRecall':round(intersection/max(1,int(m.sum())),3)})
    return {'vertices':verts.tolist(),'faces':faces.tolist(),'voxelCount':int(valid.sum()),'priorVoxelCount':int(priorCount),'perViewVoxelCount':per_view,'step':step,'projectedOverlap':projected,'method':'joint-guided two-view calibrated visual hull (only observed intersecting silhouettes)'}
